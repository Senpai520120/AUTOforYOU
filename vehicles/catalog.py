"""Make/model catalogue (8.1): one place that turns free text into a catalogue record.

The data helpers take the model classes as arguments, so the data migration can pass historical models.
No network and no built-in list of makes: the owner loads the data (see import_vehicle_catalog).
"""
import json
from functools import cache
from pathlib import Path

from django.db import transaction
from django.db.models import Q
from django.utils.text import slugify


def normalize_key(text) -> str:
    """Comparison form: no case, no whitespace."""
    return ''.join(str(text or '').split()).casefold()


def clean_name(text) -> str:
    return ' '.join(str(text or '').split())


def unique_slug(queryset, name) -> str:
    base = slugify(name, allow_unicode=True)[:90] or 'x'
    slug, n = base, 2
    while queryset.filter(slug=slug).exists():
        slug, n = f'{base}-{n}', n + 1
    return slug


def _find(queryset, key):
    """Active record whose own name or alias equals the key."""
    if not key:
        return None
    return queryset.filter(Q(search_key=key) | Q(aliases__alias=key), is_active=True).order_by('pk').first()


def resolve_make(text):
    from .models import VehicleMake

    return _find(VehicleMake.objects.all(), normalize_key(text))


def resolve_model(make, text):
    """`make` is a VehicleMake or its id; a model of another make is not found."""
    from .models import VehicleModel

    if make is None:
        return None
    make_id = getattr(make, 'pk', make)
    return _find(VehicleModel.objects.filter(make_id=make_id), normalize_key(text))


def canonical_make_name(text):
    """Catalogue spelling of a make («vw» -> «Volkswagen»); unknown text is returned unchanged (lot import)."""
    make = resolve_make(text)
    return make.name if make else text


def get_or_create_make(name, make_model):
    key = normalize_key(name)
    found = _find(make_model.objects.all(), key) or make_model.objects.filter(search_key=key).first()
    if found:
        return found
    name = clean_name(name)[:100]
    return make_model.objects.create(name=name, search_key=key[:100], slug=unique_slug(make_model.objects.all(), name))


def get_or_create_model(make, name, model_model):
    key = normalize_key(name)
    siblings = model_model.objects.filter(make_id=make.pk)
    found = _find(siblings, key) or siblings.filter(search_key=key).first()
    if found:
        return found
    name = clean_name(name)[:100]
    return model_model.objects.create(make=make, name=name, search_key=key[:100], slug=unique_slug(siblings, name))


@cache
def _standard_aliases() -> dict:
    """{key of a make name: its usual Ukrainian and Russian spellings} from make_aliases.json."""
    rows = json.loads(Path(__file__).with_name('make_aliases.json').read_text(encoding='utf-8'))
    return {normalize_key(name): row['aliases'] for row in rows for name in row['makes']}


def add_standard_aliases(make, make_model, alias_model) -> None:
    """Adds the missing spellings of one make; a spelling that already leads somewhere is left as is."""
    for alias in map(normalize_key, _standard_aliases().get(make.search_key, ())):
        if make_model.objects.filter(search_key=alias).exists():
            continue
        alias_model.objects.get_or_create(alias=alias, defaults={'make_id': make.pk})


def adopt_listing_texts(listings, make_model, model_model) -> int:
    """Creates catalogue records from the text of unlinked listings and links them (data migration, seeds).

    Spellings differing only in case or spaces collapse into one record; aliases are never guessed.
    The listing text is left as is.
    """
    linked, cache = 0, {}
    rows = listings.filter(make_ref__isnull=True).order_by('pk').values_list('pk', 'make', 'model')
    for pk, make_text, model_text in list(rows):
        if not normalize_key(make_text):
            continue
        key = (normalize_key(make_text), normalize_key(model_text))
        if key not in cache:
            make = get_or_create_make(make_text, make_model)
            model = get_or_create_model(make, model_text, model_model) if key[1] else None
            cache[key] = (make, model)
        make, model = cache[key]
        listings.filter(pk=pk).update(make_ref=make, model_ref=model)
        linked += 1
    return linked


@transaction.atomic
def add_catalogue(makes: dict[str, dict[str, list[str]]], make_aliases: dict[str, list[str]]) -> tuple[int, int]:
    """Adds {make: {model: other spellings}}; existing records and spellings stay. (new makes, new models)"""
    from .models import VehicleMake, VehicleMakeAlias, VehicleModel, VehicleModelAlias

    before = VehicleMake.objects.count(), VehicleModel.objects.count()
    for make_name, models in makes.items():
        make = get_or_create_make(make_name, VehicleMake)
        for alias in map(normalize_key, make_aliases.get(make_name, ())):
            if not VehicleMake.objects.filter(search_key=alias).exists():
                VehicleMakeAlias.objects.get_or_create(alias=alias, defaults={'make': make})
        aliases = []
        for name, spellings in models.items():
            model = get_or_create_model(make, name, VehicleModel)
            keys = {normalize_key(spelling)[:100] for spelling in spellings} - {model.search_key}
            aliases += [VehicleModelAlias(model=model, alias=key) for key in sorted(keys)]
        # A spelling that is a model of its own, or leads to another one, is left alone.
        taken = set(VehicleModel.objects.filter(make=make).values_list('search_key', flat=True))
        taken |= set(VehicleModelAlias.objects.filter(model__make=make).values_list('alias', flat=True))
        VehicleModelAlias.objects.bulk_create([alias for alias in aliases if alias.alias not in taken])
    return VehicleMake.objects.count() - before[0], VehicleModel.objects.count() - before[1]


@transaction.atomic
def merge_makes(target, sources) -> None:
    """Moves listings, models and aliases of `sources` into `target`; the sources stay, deactivated."""
    from local_listings.models import LocalListing
    from local_listings.search import refresh_search_keys

    from .models import VehicleMakeAlias, VehicleModel, VehicleModelAlias

    merged_makes, merged_models = {}, {}
    for source in sources:
        if source.pk == target.pk:
            continue
        merged_makes[str(source.pk)] = str(target.pk)
        for model in VehicleModel.objects.filter(make=source):
            twin = VehicleModel.objects.filter(make=target, search_key=model.search_key).first()
            if twin is None:
                model.make = target
                model.slug = unique_slug(VehicleModel.objects.filter(make=target), model.name)
                model.save(update_fields=['make', 'slug'])
                continue
            merged_models[str(model.pk)] = str(twin.pk)
            LocalListing.objects.filter(model_ref=model).update(model_ref=twin, model=twin.name)
            for alias in model.aliases.all():
                VehicleModelAlias.objects.get_or_create(model=twin, alias=alias.alias)
            model.aliases.all().delete()
            model.is_active = False
            model.save(update_fields=['is_active'])
        LocalListing.objects.filter(make_ref=source).update(make_ref=target, make=target.name)
        VehicleMakeAlias.objects.filter(make=source).update(make=target)
        # Saved searches and old links keep the old spelling: it must lead to the target.
        VehicleMakeAlias.objects.get_or_create(alias=source.search_key, defaults={'make': target})
        source.is_active = False
        source.save(update_fields=['is_active'])
    refresh_search_keys(LocalListing.objects.filter(make_ref=target))
    _repoint_saved_searches(merged_makes, merged_models)


def _repoint_saved_searches(makes: dict[str, str], models: dict[str, str]) -> None:
    """Saved searches of ads keep catalogue ids: those of merged records would find nothing."""
    from saved_searches.models import SavedSearch

    searches = SavedSearch.objects.select_for_update().filter(
        kind=SavedSearch.Kind.LOCAL, filters__has_any_keys=['make_id', 'model_id'])
    for search in searches:
        filters = dict(search.filters)
        if 'make_id' in filters:
            ids = [makes.get(pk, pk) for pk in str(filters['make_id']).split(',')]
            filters['make_id'] = ','.join(dict.fromkeys(ids))
        if 'model_id' in filters:
            filters['model_id'] = models.get(str(filters['model_id']), filters['model_id'])
        if filters != search.filters:
            SavedSearch.objects.filter(pk=search.pk).update(filters=filters)
