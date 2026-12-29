from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from .calculator import EV_FUEL_TYPES, HYBRID_FUEL_TYPES
from .inputs import ROUTE_DEFAULTS
from .models import Calculation
from .us_states import US_STATES


class CalculateInputSerializer(serializers.Serializer):
    # 10.17: clear messages in Ukrainian; price and year are required, an empty field is not 0
    auction_price_usd = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('0'),
        error_messages={'required': 'Вкажіть ціну аукціону ($).', 'null': 'Вкажіть ціну аукціону ($).',
                        'invalid': 'Ціна аукціону має бути числом.',
                        'min_value': "Ціна аукціону не може бути від'ємною."},
    )
    # Electric cars do not need a volume (empty = 0); for the others validate() checks it
    engine_cc = serializers.IntegerField(
        min_value=0, max_value=10000, required=False, allow_null=True,
        error_messages={'invalid': "Об'єм двигуна має бути цілим числом (см³).",
                        'min_value': "Об'єм двигуна не може бути від'ємним.",
                        'max_value': "Об'єм двигуна не може перевищувати 10000 см³."},
    )
    fuel_type = serializers.ChoiceField(
        choices=['petrol', 'diesel', 'electric', 'hybrid', 'phev'],
        error_messages={'required': 'Оберіть тип палива.', 'invalid_choice': 'Оберіть тип палива зі списку.'},
    )
    # Engine of a hybrid or plug-in hybrid: a diesel one has another excise base. Ignored for other fuels.
    hybrid_engine = serializers.ChoiceField(
        choices=['petrol', 'diesel'], required=False,
        error_messages={'invalid_choice': 'Оберіть тип двигуна гібрида зі списку.'},
    )
    vehicle_year = serializers.IntegerField(
        min_value=1900,
        error_messages={'required': 'Вкажіть рік випуску.', 'null': 'Вкажіть рік випуску.',
                        'invalid': 'Рік випуску має бути числом.', 'min_value': 'Вкажіть коректний рік випуску.'},
    )
    # Battery capacity in kWh (2.5, 02-Q3): required and > 0 for electric, not needed for the others
    battery_capacity_kwh = serializers.DecimalField(
        max_digits=5, decimal_places=1, min_value=Decimal('0'), max_value=Decimal('300'),
        required=False, allow_null=True,
    )
    auction = serializers.ChoiceField(choices=['copart', 'iaai'], default='copart')
    # Member / payment / title type (buyer fee tier). Not passed - the default from
    # pricing.inputs.FORM_DEFAULTS (02-C11).
    member_type = serializers.ChoiceField(choices=['public', 'licensed', 'broker'], required=False)
    payment_type = serializers.ChoiceField(choices=['secured', 'unsecured'], required=False)
    title_type = serializers.ChoiceField(choices=['clean', 'salvage', 'any'], required=False)
    auction_location = serializers.CharField(max_length=100, default=ROUTE_DEFAULTS['auction_location'])
    # State of the auction yard (2.20): when given, it replaces `auction_location` with its tariff region.
    us_state = serializers.ChoiceField(
        choices=US_STATES, required=False, error_messages={'invalid_choice': 'Оберіть штат зі списку.'})
    us_port = serializers.CharField(max_length=50, default=ROUTE_DEFAULTS['us_port'])
    # EU port - data (02-C4): select_rates checks that the route exists (no active freight/delivery - 422).
    eu_port = serializers.CharField(max_length=20, default=ROUTE_DEFAULTS['eu_port'])
    # Delivery in Ukraine (2.7): id from /rates/ ua_delivery_rates; not given - «уточнюється менеджером».
    ua_delivery_rate = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    # Repair (9.60): an admin range by id (from /rates/) or the visitor's own bounds; never a part of the total.
    repair_rate = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    repair_min_usd = serializers.DecimalField(
        max_digits=8, decimal_places=2, min_value=Decimal('0'), required=False, allow_null=True,
        error_messages={'invalid': 'Сума ремонту має бути числом.',
                        'min_value': "Сума ремонту не може бути від'ємною.",
                        'max_digits': 'Сума ремонту завелика.', 'max_whole_digits': 'Сума ремонту завелика.'},
    )
    repair_max_usd = serializers.DecimalField(
        max_digits=8, decimal_places=2, min_value=Decimal('0'), required=False, allow_null=True,
        error_messages={'invalid': 'Сума ремонту має бути числом.',
                        'min_value': "Сума ремонту не може бути від'ємною.",
                        'max_digits': 'Сума ремонту завелика.', 'max_whole_digits': 'Сума ремонту завелика.'},
    )
    # Customs clearance date (YYYY-MM-DD). The NBU rate is taken by it.
    # If not given - today. The latest rate not later than this date is taken;
    # there is no rate «from the future» (02-Q5).
    calculation_date = serializers.DateField(required=False, allow_null=True, default=None)

    def validate_vehicle_year(self, value):
        # Next model year is already on sale; anything later does not exist. Not a field bound: the year moves.
        if value > timezone.localdate().year + 1:
            raise serializers.ValidationError('Вкажіть коректний рік випуску.')
        return value

    def validate_calculation_date(self, value):
        # 2.17 (E10): future (not yet valid) tariffs are not shown to a guest. There is no lower bound.
        if value is not None and value > timezone.localdate():
            raise serializers.ValidationError('Дата не може бути в майбутньому')
        return value

    def validate(self, attrs):
        # The excise of an electric car is calculated by the battery (calculator.EV_FUEL_TYPES),
        # the others by engine volume.
        is_ev = attrs['fuel_type'] in EV_FUEL_TYPES
        attrs['engine_cc'] = attrs.get('engine_cc') or 0
        if not is_ev and attrs['engine_cc'] < 1:
            raise serializers.ValidationError({'engine_cc': "Вкажіть об'єм двигуна (см³)."})
        if is_ev:
            kwh = attrs.get('battery_capacity_kwh')
            if kwh is None or kwh <= 0:
                raise serializers.ValidationError({'battery_capacity_kwh': 'Вкажіть ємність батареї (кВт·год).'})
        else:
            attrs['battery_capacity_kwh'] = None
        if attrs['fuel_type'] in HYBRID_FUEL_TYPES:
            attrs.setdefault('hybrid_engine', 'petrol')
        else:
            attrs.pop('hybrid_engine', None)
        _validate_own_repair(attrs)
        return attrs


def _validate_own_repair(attrs) -> None:
    low, high = attrs.get('repair_min_usd'), attrs.get('repair_max_usd')
    if low is None and high is None:
        return
    if low is None:
        raise serializers.ValidationError({'repair_min_usd': 'Вкажіть суму ремонту «від» ($).'})
    if high is None:
        raise serializers.ValidationError({'repair_max_usd': 'Вкажіть суму ремонту «до» ($).'})
    if high < low:
        raise serializers.ValidationError({'repair_max_usd': 'Сума «до» не може бути меншою за суму «від».'})
    if attrs.get('repair_rate') is not None:
        raise serializers.ValidationError(
            {'repair_rate': 'Оберіть тип пошкодження або вкажіть власну оцінку, не обидва.'})


class CalculationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Calculation
        # No `rates_snapshot`: it names tariff ids and broker fee parameters, which a buyer does not see (Q11).
        fields = ('id', 'user', 'inputs_snapshot', 'breakdown',
                  'total_usd', 'total_uah', 'is_estimate', 'created_at', 'share_token')
        read_only_fields = fields


class ShareAccessSerializer(serializers.Serializer):
    # A guest proves the calculation is theirs; a signed-in owner sends nothing.
    calculation_token = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')


class SharedLookupSerializer(serializers.Serializer):
    share_token = serializers.CharField(max_length=43)


# What a shared link shows is listed here field by field: anything new in a snapshot stays private by default.
SHARED_BREAKDOWN_FIELDS = (
    'auction_price_usd', 'auction_fee_usd', 'us_land_usd', 'ocean_freight_usd', 'eu_to_ua_usd',
    'excise_eur', 'excise_uah', 'duty_usd', 'duty_uah', 'vat_uah', 'pension_fund_uah', 'customs_total_uah',
    'total_usd', 'total_usd_full', 'total_uah',
    'ua_delivery_usd', 'ua_delivery_pending', 'broker_services_pending',
)
SHARED_VEHICLE_FIELDS = ('vehicle_year', 'fuel_type', 'hybrid_engine', 'engine_cc', 'battery_capacity_kwh', 'auction')
SHARED_RATE_FIELDS = ('duty_rate', 'vat_rate', 'pension_fund_rate')
SHARED_REPAIR_FIELDS = ('source', 'damage_type', 'min_usd', 'max_usd', 'currency')


def shared_calculation(calculation) -> dict:
    """The public view of a frozen snapshot: no owner, no tariff ids or parameters, nothing recalculated."""
    inputs, rates, breakdown = calculation.inputs_snapshot, calculation.rates_snapshot, calculation.breakdown
    repair = breakdown.get('repair')
    return {
        'created_at': timezone.localdate(calculation.created_at).isoformat(),
        'is_estimate': calculation.is_estimate,
        # A snapshot written before the flag existed cannot vouch for its rates.
        'is_demo': rates.get('is_demo', True),
        'rates_date': rates.get('rates_date'),
        'rates_updated_on': rates.get('rates_updated_on'),
        'exchange_rate_date': rates.get('usd_to_uah_date'),
        'usd_to_uah': rates.get('usd_to_uah'),
        'applied_rates': {key: rates.get(key) for key in SHARED_RATE_FIELDS},
        'vehicle': {key: inputs.get(key) for key in SHARED_VEHICLE_FIELDS},
        'breakdown': {
            **{key: breakdown.get(key) for key in SHARED_BREAKDOWN_FIELDS},
            'broker_services': [
                {'title': item.get('title'), 'amount_usd': item.get('amount_usd')}
                for item in breakdown.get('broker_services') or []
            ],
            'repair': {key: repair.get(key) for key in SHARED_REPAIR_FIELDS} if repair else None,
        },
    }
