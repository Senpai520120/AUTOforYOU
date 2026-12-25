"""Нормализация названий населённых пунктов для поиска и сопоставления (задача 8.2, A3.1/A3.2).

Пользователь печатает «Кам'янське», в реестре «Кам’янське» — это одно имя. Нормализация: нижний регистр,
единый апостроф, единый дефис, схлопнутые пробелы. Результат хранится в ``City.search_name``.
"""
import re

from django.conf import settings
from django.db.models import Case, IntegerField, Q, Value, When
from django.utils.text import slugify

_APOSTROPHES = re.compile(r"[\u2019\u02bc\u2018`\u00b4\u02b9\u2032']")
_DASHES = re.compile(r'[\u2010\u2011\u2012\u2013\u2014\u2015\u2212-]')
_SPACES = re.compile(r'\s+')

# (region, former name, present name). Verkhovna Rada, 16.06.2022, 19.09.2024 and 09.10.2024. People still type
# the former names, so the search finds the town by either.
RENAMED_TOWNS = (
    ('Дніпропетровська область', 'Новомосковськ', 'Самар'),
    ('Дніпропетровська область', 'Першотравенськ', 'Шахтарське'),
    ('Житомирська область', 'Новоград-Волинський', 'Звягель'),
    ('Луганська область', 'Сєвєродонецьк', 'Сіверськодонецьк'),
    ('Луганська область', 'Новопсков', 'Айдар'),
    ('Львівська область', 'Червоноград', 'Шептицький'),
    ('Одеська область', 'Южне', 'Південне'),
    ('Харківська область', 'Красноград', 'Берестин'),
    ('Харківська область', 'Первомайський', 'Златопіль'),
)


def normalize_place_name(value: str) -> str:
    value = (value or '').lower()
    value = _APOSTROPHES.sub("'", value)
    value = _DASHES.sub('-', value)
    value = re.sub(r'\s*-\s*', '-', value)
    return _SPACES.sub(' ', value).strip()


def search_cities(q: str, region_id=None, limit=None):
    """Поиск пункта (8.2): сначала начало слова, затем вхождение; внутри - крупные выше, потом по имени.

    Короче CITY_SEARCH_MIN_CHARS - пусто. Только is_active. Не больше CITY_SEARCH_LIMIT.
    """
    from .models import City

    term = normalize_place_name(q)
    if len(term) < int(settings.CITY_SEARCH_MIN_CHARS):
        return City.objects.none()
    cap = int(settings.CITY_SEARCH_LIMIT)
    limit = cap if limit is None else max(1, min(int(limit), cap))
    renamed = Q()
    for region, former, present in RENAMED_TOWNS:
        if normalize_place_name(former).startswith(term):
            renamed |= Q(region__name=region, search_name=normalize_place_name(present), is_major=True)
    qs = City.objects.filter(Q(search_name__contains=term) | renamed, is_active=True).select_related('region')
    if region_id is not None:
        qs = qs.filter(region_id=region_id)
    word_start = renamed | Q(search_name__startswith=term) | Q(search_name__contains=f' {term}') | Q(
        search_name__contains=f'-{term}')
    return qs.annotate(
        _rank=Case(When(word_start, then=Value(0)), default=Value(1), output_field=IntegerField()),
    ).order_by('_rank', '-is_major', 'name', 'pk')[:limit]


def slugify_uk(text: str) -> str:
    transliteration = {
        'а': 'a', 'б': 'b', 'в': 'v', 'г': 'h', 'ґ': 'g', 'д': 'd', 'е': 'e',
        'є': 'ye', 'ж': 'zh', 'з': 'z', 'и': 'y', 'і': 'i', 'ї': 'yi', 'й': 'y',
        'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r',
        'с': 's', 'т': 't', 'у': 'u', 'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch',
        'ш': 'sh', 'щ': 'shch', 'ь': '', 'ю': 'yu', 'я': 'ya',
        "'": '', '\u2019': '', '\u02bc': '',
    }
    result = []
    for ch in text.lower():
        result.append(transliteration.get(ch, ch))
    slug = ''.join(result)
    return slugify(slug, allow_unicode=False)
