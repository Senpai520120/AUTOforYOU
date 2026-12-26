"""The ad form of the bot (partner ads): which fields are asked, in what order, and how an answer is read.

A step names a field of ``LocalListingCreateSerializer``: its choices, limits and error texts come from there.
A new optional field of the site form is one more ``Step`` with ``optional`` and a question in ``text_registry.py``.
"""
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from local_listings.models import City, ImportOrigin
from local_listings.places import normalize_place_name, search_cities
from local_listings.serializers import LocalListingCreateSerializer
from local_listings.validators import engine_volume_to_cc, format_litres, plain_number
from telegram_bot.formatting import format_price
from telegram_bot.texts import get_text
from vehicles.catalog import normalize_key, resolve_make, resolve_model
from vehicles.models import VehicleMake, VehicleModel

PHOTOS = 'photos'
PREVIEW = 'preview'  # not a question: the filled form waits for «send»
MAX_OPTIONS = 12     # buttons under one question
# «100 тис», «185 000 км» typed under the question about the mileage
# Matched without the spaces: several optional spaces in a row would hang the bot on a long line of them.
TYPED_MILEAGE = re.compile(r'(?P<number>\d+(?:[.,]\d+)?)(?P<thousands>(?:тис|тыс)[^\W\d]{0,6}\.?)?(?:км\.?)?', re.IGNORECASE)


@dataclass(frozen=True)
class Found:
    """Search result: ``exact`` is taken at once, otherwise ``options`` become buttons."""
    exact: int | None
    options: list[tuple[str, str]]


@dataclass(frozen=True)
class Step:
    field: str
    ask: str                                              # key of the question in text_registry.REGISTRY
    label: str = ''                                       # empty: the label of the site form
    search: Callable[[str, dict], Found] | None = None    # the answer is looked up, not typed in full
    optional: Callable[[dict], bool] = lambda data: False   # may be skipped
    asked: Callable[[dict], bool] = lambda data: True       # makes sense with the answers given so far


def _always(data) -> bool:
    return True


def _imported(data) -> bool:
    return bool(data.get('import_origin'))


def _vin_optional(data) -> bool:
    return data.get('import_origin') != ImportOrigin.USA  # the USA badge needs a VIN (4.11)


def _catalog(queryset, exact, text) -> Found:
    key = normalize_key(text)
    if exact is not None or not key:
        return Found(exact and exact.pk, [])
    names = list(queryset.filter(search_key__contains=key)) + list(queryset.filter(aliases__alias__contains=key))
    unique = {record.pk: record for record in names}.values()
    ranked = sorted(unique, key=lambda record: not record.search_key.startswith(key))
    return Found(None, [(str(record.pk), record.name) for record in ranked[:MAX_OPTIONS]])


def _find_make(text, data) -> Found:
    return _catalog(VehicleMake.objects.filter(is_active=True), resolve_make(text), text)


def _models(data):
    return VehicleModel.objects.filter(make_id=data.get('make_id'), is_active=True)


def _find_model(text, data) -> Found:
    return _catalog(_models(data), resolve_model(data.get('make_id'), text), text)


def only_body(model_id) -> str:
    """The body type of a model that is made in one only."""
    bodies = VehicleModel.objects.filter(pk=model_id).values_list('usual_bodies', flat=True).first()
    return bodies[0] if bodies and len(bodies) == 1 else ''


def _find_city(text, data) -> Found:
    cities = list(search_cities(text, limit=MAX_OPTIONS))
    if len(cities) == 1 and cities[0].search_name == normalize_place_name(text):
        return Found(cities[0].pk, [])
    return Found(None, [(str(city.pk), city.label) for city in cities])


STEPS = (
    Step('make_id', 'ad_ask_make', label='Марка', search=_find_make),
    Step('model_id', 'ad_ask_model', label='Модель', search=_find_model),
    Step('year', 'ad_ask_number'),
    Step('mileage_km', 'ad_ask_number'),
    Step('fuel_type', 'ad_ask_choice'),
    Step('engine_cc', 'ad_ask_engine', label="Об'єм двигуна, л", optional=_always),
    Step('transmission', 'ad_ask_choice'),
    Step('body_type', 'ad_ask_choice'),
    Step('drive_type', 'ad_ask_choice'),
    Step('color', 'ad_ask_choice'),
    Step('condition', 'ad_ask_choice'),
    Step('customs_cleared', 'ad_ask_choice'),
    Step('accident', 'ad_ask_choice'),
    Step('import_origin', 'ad_ask_choice', label='Звідки пригнано', optional=_always),
    Step('vin', 'ad_ask_vin', label='VIN', optional=_vin_optional),
    Step('auction_history_url', 'ad_ask_auction', optional=_always, asked=_imported),
    Step('price', 'ad_ask_price'),
    Step('currency', 'ad_ask_choice'),
    Step('price_type', 'ad_ask_choice'),
    Step('city', 'ad_ask_city', label='Населений пункт', search=_find_city),
    Step('description', 'ad_ask_description', optional=_always),
    Step(PHOTOS, 'ad_ask_photos', label='Фото'),
)
STEP_BY_FIELD = {step.field: step for step in STEPS}
# The two marks of the site form, set on the preview. Field -> button text.
CONSENTS = {'agreed_to_rules': 'btn_ad_agree_rules', 'legal_confirmed': 'btn_ad_agree_legal'}
# Answers that lose their meaning when another one changes.
DEPENDENT = {'make_id': 'model_id'}


def _field(name):
    return LocalListingCreateSerializer().fields[name]


def label(step: Step) -> str:
    return step.label or str(_field(step.field).label)


def options(step: Step, data: dict) -> list[tuple[str, str]]:
    """(value, text) of the buttons under the question; empty when the answer is typed."""
    if step.field == PHOTOS:
        return []
    if step.field == 'model_id':  # a short list needs no typing
        models = list(_models(data)[:MAX_OPTIONS + 1])
        return [(str(m.pk), m.name) for m in models] if len(models) <= MAX_OPTIONS else []
    field = _field(step.field)
    if isinstance(field, serializers.BooleanField):
        return [('true', get_text('btn_yes')), ('false', get_text('btn_no'))]
    if isinstance(field, serializers.ChoiceField):
        return [(str(value), str(text)) for value, text in field.choices.items()]
    return []


def typed(step: Step) -> bool:
    """The answer is a message; False - only buttons (or photos)."""
    return step.search is not None or (step.field != PHOTOS and not options(step, {}))


def _typed_volume(raw: str) -> int:
    try:
        return engine_volume_to_cc(raw)
    except DjangoValidationError as err:
        raise serializers.ValidationError(err.messages) from None


def _typed_mileage(raw: str) -> str:
    match = TYPED_MILEAGE.fullmatch(re.sub(r'\s', '', raw))
    if match is None:
        return raw  # the error of the site explains it
    if match['thousands']:  # «1,5 тис»: the separator is a fraction here
        number = Decimal(match['number'].replace(',', '.')) * 1000
    else:
        number = Decimal(plain_number(match['number']))
    return str(int(number)) if number == int(number) else str(number)


def read_answer(step: Step, raw):
    """The answer as the site form would send it, or the ``ValidationError`` of the site."""
    serializer = LocalListingCreateSerializer()
    field = serializer.fields[step.field]
    if step.field == 'engine_cc':
        raw = _typed_volume(raw)
    elif step.field == 'mileage_km' and isinstance(raw, str):
        raw = _typed_mileage(raw)
    elif isinstance(raw, str) and isinstance(field, serializers.IntegerField | serializers.DecimalField):
        raw = plain_number(raw)
    value = field.run_validation(raw)
    check = getattr(serializer, f'validate_{step.field}', None)
    if check is not None:
        value = check(value)
    return field.to_representation(value)


def asked_steps(data: dict) -> list[Step]:
    return [step for step in STEPS if step.asked(data)]


def answered(step: Step, data: dict) -> bool:
    """A skipped question stays answered only while it may be skipped."""
    return step.field in data and (data[step.field] is not None or step.optional(data))


def next_field(data: dict) -> str:
    """The first question without an answer: after a correction the user is back where he was."""
    return next((step.field for step in asked_steps(data) if not answered(step, data)), PREVIEW)


def previous_field(field: str, data: dict) -> str:
    fields = [step.field for step in asked_steps(data)]
    return fields[max(0, fields.index(field) - 1)]


def shown(step: Step, data: dict, photos=()) -> str:
    """The saved answer in words."""
    value = data.get(step.field)
    if step.field == PHOTOS:
        return str(len(photos))
    if value in (None, ''):
        return '—'
    if step.field == 'make_id':
        return VehicleMake.objects.filter(pk=value).values_list('name', flat=True).first() or '—'
    if step.field == 'model_id':
        return VehicleModel.objects.filter(pk=value).values_list('name', flat=True).first() or '—'
    if step.field == 'city':
        city = City.objects.filter(pk=value).select_related('region').first()
        return city.label if city else '—'
    if step.field in ('price', 'mileage_km'):
        return format_price(value)
    if step.field == 'engine_cc':
        return f'{format_litres(value)} л'
    if isinstance(value, bool):
        return get_text('btn_yes' if value else 'btn_no')
    return dict(options(step, data)).get(value, str(value))


def payload(data: dict) -> dict:
    """Body of the site's «create» request."""
    body = {step.field: data.get(step.field) for step in asked_steps(data) if step.field != PHOTOS}
    body = {name: value for name, value in body.items() if value is not None}
    if 'import_origin' not in data and data.get('imported_from_usa'):  # a draft begun before 9.65
        body['imported_from_usa'] = True
    body['region'] = City.objects.filter(pk=data.get('city')).values_list('region_id', flat=True).first()
    return body
