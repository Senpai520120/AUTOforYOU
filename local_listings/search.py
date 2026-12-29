"""Text search of the catalog (9.11).

PostgreSQL: every word of the query must be found in the listing, in one of these places:
make, model and city (`LocalListing.search_key`, trigram GIN index), a make/model alias from the catalog,
the description (full text, GIN index), or a structured field the word names («дизель», «2.5», «2018»).
Typos are matched only when requested (`similar=True`), and not in the description. Other databases keep
the plain substring search.

`search_key` holds no VIN, phone or seller data.
"""

import re
import unicodedata

from django.contrib.postgres.search import SearchQuery, SearchVector, TrigramStrictWordSimilarity
from django.db import connection
from django.db.models import Case, FloatField, Q, Value, When

from vehicles.models import VehicleMakeAlias, VehicleModelAlias

# A longer query is cut: every word adds conditions to the SQL.
MAX_WORDS = 8
MAX_WORD_LEN = 30
# Trigram similarity of a typed word to the closest word of an ad: «toyta» - «toyota» is 0.44,
# while two models with a common beginning («camry» - «camaro») stay near 0.3.
SIMILARITY = 0.4
# Shorter words have too few trigrams to tell a typo from another word.
MIN_SIMILAR_LEN = 4
_MAX_ALIAS_WORDS = 3

_QUERY_WORD = re.compile(r"\d+[.,]\d+|[^\W_]+")
_NAME_WORD = re.compile(r"[^\W_]+")
_LETTERS_OR_DIGITS = re.compile(r"\d+|[^\W\d_]+")
_ENGINE_VOLUME = re.compile(r"[0-9]\.[0-9]")
_YEAR = re.compile(r"(19|20)[0-9]{2}")

_CYRILLIC = str.maketrans(
    {
        "а": "a",
        "б": "b",
        "в": "v",
        "г": "g",
        "ґ": "g",
        "д": "d",
        "е": "e",
        "є": "e",
        "ё": "e",
        "э": "e",
        "ж": "zh",
        "з": "z",
        "и": "i",
        "і": "i",
        "ї": "i",
        "й": "i",
        "ы": "i",
        "к": "k",
        "л": "l",
        "м": "m",
        "н": "n",
        "о": "o",
        "п": "p",
        "р": "r",
        "с": "s",
        "т": "t",
        "у": "u",
        "ф": "f",
        "х": "h",
        "ц": "ts",
        "ч": "ch",
        "ш": "sh",
        "щ": "sh",
        "ъ": None,
        "ь": None,
        "ю": "iu",
        "я": "ia",
    }
)
# Applied to both sides, so «camry» and «камрі», «mercedes» and «мерседес» get the same key.
_SOUNDS = (
    (re.compile("ph"), "f"),
    (re.compile("ck"), "k"),
    (re.compile("ch"), "sh"),
    (re.compile("c(?=[eiy])"), "s"),
    (re.compile("c"), "k"),
    (re.compile("q"), "k"),
    (re.compile("w"), "v"),
    (re.compile("x"), "ks"),
    (re.compile("j"), "dzh"),
    (re.compile("ee"), "i"),
    (re.compile("oo"), "u"),
    (re.compile("y"), "i"),
    (re.compile(r"([^\W\d_])\1+"), r"\1"),
)


def spelling_key(word: str) -> str:
    """A word as it sounds in Latin letters: one form for the Cyrillic and the Latin spelling."""
    key = word.casefold().translate(_CYRILLIC)
    for pattern, replacement in _SOUNDS:
        key = pattern.sub(replacement, key)
    return key


def build_search_key(*names: str) -> str:
    """Words of the names as spelling keys, space-padded so a word start is findable.

    «CX-5» is stored as «cx», «5» and «cx5»; «RAV4» also as «rav» and «4».
    """
    words = []
    for name in names:
        parts = _NAME_WORD.findall(unicodedata.normalize("NFC", name or "").casefold())
        words += parts
        if len(parts) > 1:
            words.append("".join(parts))
        for part in parts:
            pieces = _LETTERS_OR_DIGITS.findall(part)
            if len(pieces) > 1:
                words += pieces
    keys = dict.fromkeys(filter(None, map(spelling_key, words)))
    return f" {' '.join(keys)} " if keys else ""


def refresh_search_keys(listings) -> None:
    """Recomputes `search_key` after names were changed by `update()`, which skips `save()`."""
    changed = []
    for listing in listings.select_related('city').only('make', 'model', 'search_key', 'city__name').iterator():
        key = build_search_key(listing.make, listing.model, listing.city.name)
        if key != listing.search_key:
            listing.search_key = key
            changed.append(listing)
    listings.model.objects.bulk_update(changed, ['search_key'], batch_size=500)


def query_words(text: str) -> list[str]:
    """Words of a query; a decimal («2,5») stays one word, one-letter Cyrillic prepositions are dropped."""
    found = _QUERY_WORD.findall(unicodedata.normalize("NFC", text).casefold())
    words = dict.fromkeys(
        word[:MAX_WORD_LEN].replace(",", ".") for word in found if not (len(word) == 1 and "а" <= word <= "ӿ")
    )
    return list(words)[:MAX_WORDS]


def _attribute_words():
    """{spelling key: (field, value)} from the Ukrainian labels and the codes of the choice fields."""
    from .models import LocalListing

    choices = {
        "fuel_type": LocalListing.FuelType,
        "transmission": LocalListing.Transmission,
        "body_type": LocalListing.BodyType,
        "drive_type": LocalListing.DriveType,
        "color": LocalListing.Color,
    }
    return {
        spelling_key(word): (field, value)
        for field, enum in choices.items()
        for value, label in enum.choices
        if value != "other"
        for word in (value, label)
    }


def _structured_match(word: str, key: str, attributes) -> Q | None:
    """The column a word speaks about: fuel, gearbox, body, drive, colour, engine volume or year."""
    matches = Q()
    for name, (field, value) in attributes.items():
        # the longer labels also start the adjective: «дизель» - «дизельний»
        if key == name or (len(name) >= 5 and key.startswith(name)):
            matches |= Q(**{field: value})
    if _ENGINE_VOLUME.fullmatch(word):
        volume = int(word[0]) * 1000 + int(word[2]) * 100
        matches |= Q(engine_cc__gte=volume - 50, engine_cc__lt=volume + 50)
    if _YEAR.fullmatch(word):
        matches |= Q(year=int(word))
    return matches or None


def _alias_matches(words: list[str]) -> list[Q]:
    """For every word, the makes and models it names through an alias («шкода», «ленд крузер»)."""
    spans = {}
    for size in range(1, _MAX_ALIAS_WORDS + 1):
        for start in range(len(words) - size + 1):
            spans.setdefault("".join(words[start : start + size]), []).extend(range(start, start + size))
    matches = [Q() for _ in words]
    for alias_model, record, field in (
        (VehicleMakeAlias, "make", "make_ref_id"),
        (VehicleModelAlias, "model", "model_ref_id"),
    ):
        found = alias_model.objects.filter(alias__in=spans, **{f"{record}__is_active": True})
        for alias, record_id in found.values_list("alias", f"{record}_id"):
            for index in spans[alias]:
                matches[index] |= Q(**{field: record_id})
    return matches


def _description_match(word: str) -> Q:
    # `word` has only letters, digits and a dot, so quoting it is enough for a raw tsquery
    term = f"'{word}':*" if len(word) >= 3 else f"'{word}'"
    return Q(description_vector=SearchQuery(term, search_type="raw", config="simple"))


def description_vector():
    """The expression of the full text index; the query must build exactly the same one."""
    return SearchVector("description", config="simple")


def apply_search(queryset, text: str, *, similar: bool = False):
    """Keeps the ads matching every word of `text` and annotates `search_rank` (PostgreSQL).

    `similar` also accepts words that only look alike (typos), but not words of the description; the caller
    uses it when nothing matches exactly.
    """
    if connection.vendor != "postgresql":
        return queryset.filter(Q(make__icontains=text) | Q(model__icontains=text) | Q(description__icontains=text))
    words = query_words(text)
    if not words:
        return queryset.none()

    attributes = _attribute_words()
    queryset = queryset.alias(description_vector=description_vector())
    rank = Value(0.0, output_field=FloatField())
    for index, (word, alias_match) in enumerate(zip(words, _alias_matches(words))):
        key = spelling_key(word)
        # a one-character word is a whole word («mazda 3»), a longer one may be the start of it
        named = Q(search_key__contains=f" {key}" if len(key) > 1 else f" {key} ")
        structured = _structured_match(word, key, attributes)
        if structured is not None:
            named |= structured
        named |= alias_match
        # The similarity needs a pass over all active ads. Parsing their descriptions in the same pass takes
        # seconds on 20 thousand ads, so look-alikes are searched by the names and the fields only.
        matches = named if similar else named | _description_match(word)
        score = Case(When(named, then=Value(1.0)), default=Value(0.0), output_field=FloatField())
        if similar and len(key) >= MIN_SIMILAR_LEN and not key.isdigit():
            name = f"similarity_{index}"
            queryset = queryset.alias(**{name: TrigramStrictWordSimilarity(Value(key), "search_key")})
            matches |= Q(**{f"{name}__gte": SIMILARITY})
            score = Case(
                When(named, then=Value(1.0)),
                When(**{f"{name}__gte": SIMILARITY}, then=name),
                default=Value(0.0),
                output_field=FloatField(),
            )
        queryset = queryset.filter(matches)
        rank += score
    return queryset.annotate(search_rank=rank)
