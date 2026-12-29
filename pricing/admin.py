from django.contrib import admin, messages
from django.utils import timezone

from . import cache as pricing_cache
from .models import (
    AnalogPriceEstimate,
    AuctionFeeTier,
    AuctionFixedFee,
    BrokerServiceFee,
    Calculation,
    CalculatorSettings,
    CustomsCalcRule,
    CustomsExciseRate,
    EuToUaDeliveryRate,
    ExchangeRate,
    OceanFreightRate,
    PensionFundBracket,
    RateSource,
    RepairCostRange,
    UaDeliveryRate,
    UsLandRoute,
    UsStateRegion,
)

TARIFF_MODELS = (AuctionFeeTier, AuctionFixedFee, UsLandRoute, OceanFreightRate, EuToUaDeliveryRate,
                 CustomsExciseRate, PensionFundBracket, CustomsCalcRule, UaDeliveryRate, BrokerServiceFee)


def _unverified_active(model, today) -> int:
    return model.objects.filter(is_verified=False, valid_from__lte=today).exclude(valid_to__lt=today).count()


def unverified_active_count(today=None) -> int:
    """How many active tariffs are not yet checked by the owner (while > 0 the site shows a demo banner).

    Repair ranges are not among them: an unchecked one marks only the calculations that use it (9.60).
    """
    today = today or timezone.localdate()
    return sum(_unverified_active(model, today) for model in TARIFF_MODELS)


class TariffAdmin(admin.ModelAdmin):
    """Shared for tariffs (2.6): the «Перевірено власником» mark right in the list and the action."""
    actions = ['mark_verified']
    list_editable = ('is_verified',)

    def get_list_filter(self, request):
        return (*super().get_list_filter(request), 'is_verified')

    @admin.action(permissions=['change'], description='Позначити перевіреними')
    def mark_verified(self, request, queryset):
        updated = queryset.update(is_verified=True)
        pricing_cache.invalidate_all()  # update() does not send post_save - we clear the cache explicitly
        self.message_user(request, f'Позначено перевіреними: {updated}.', messages.SUCCESS)

    def unverified_notice(self) -> str:
        pending = unverified_active_count()
        return f'Неперевірених діючих тарифів: {pending}. Поки вони є, сайт показує демо-банер.' if pending else ''

    def changelist_view(self, request, extra_context=None):
        notice = self.unverified_notice()
        if notice:
            messages.info(request, notice)
        return super().changelist_view(request, extra_context)


@admin.register(AuctionFeeTier)
class AuctionFeeTierAdmin(TariffAdmin):
    list_display = (
        'auction', 'member_type', 'payment_type', 'title_type',
        'bid_min', 'bid_max', 'fee_flat', 'fee_percent',
        'valid_from', 'valid_to', 'checked_at', 'is_verified',
    )
    list_filter = ('auction', 'member_type', 'payment_type', 'title_type')
    ordering = ('auction', 'member_type', 'bid_min')


@admin.register(AuctionFixedFee)
class AuctionFixedFeeAdmin(TariffAdmin):
    list_display = ('auction', 'fee_type', 'title_type', 'bid_min', 'bid_max', 'amount', 'valid_from', 'valid_to',
                    'checked_at', 'is_verified')
    list_filter = ('auction', 'fee_type', 'title_type')


@admin.register(UsLandRoute)
class UsLandRouteAdmin(TariffAdmin):
    list_display = ('auction_location', 'auction_location_uk', 'us_port', 'us_port_uk', 'cost_usd', 'valid_from', 'valid_to', 'is_verified')


@admin.register(UsStateRegion)
class UsStateRegionAdmin(admin.ModelAdmin):
    list_display = ('state', 'region', 'is_active')
    list_editable = ('region', 'is_active')


@admin.register(OceanFreightRate)
class OceanFreightRateAdmin(TariffAdmin):
    list_display = ('us_port', 'us_port_uk', 'eu_port', 'eu_port_uk', 'cost_usd', 'valid_from', 'valid_to', 'is_verified')


@admin.register(EuToUaDeliveryRate)
class EuToUaDeliveryRateAdmin(TariffAdmin):
    list_display = ('eu_port', 'cost_usd', 'valid_from', 'valid_to', 'is_verified')


@admin.register(ExchangeRate)
class ExchangeRateAdmin(admin.ModelAdmin):
    list_display = ('from_currency', 'to_currency', 'rate', 'date', 'source')
    list_filter = ('from_currency', 'to_currency', 'source')
    date_hierarchy = 'date'

    def save_model(self, request, obj, form, change):
        # A manual rate edit pins it: the NBU auto-load does not overwrite a manual rate.
        if change and 'rate' in form.changed_data:
            obj.source = RateSource.MANUAL
        super().save_model(request, obj, form, change)


@admin.register(CustomsExciseRate)
class CustomsExciseRateAdmin(TariffAdmin):
    list_display = (
        'fuel_type', 'engine_cc_min', 'engine_cc_max',
        'eur_per_100cc', 'ev_excise_eur_per_kwh',
        'duty_rate', 'vat_rate', 'valid_from', 'valid_to', 'is_verified',
    )
    list_filter = ('fuel_type',)


@admin.register(PensionFundBracket)
class PensionFundBracketAdmin(TariffAdmin):
    list_display = ('min_value_uah', 'max_value_uah', 'rate', 'valid_from', 'valid_to', 'is_verified')


@admin.register(CustomsCalcRule)
class CustomsCalcRuleAdmin(TariffAdmin):
    """Customs clearance rule (2.5, Q5): the values are confirmed by the customs broker; until checked -
«орієнтовно»."""
    list_display = ('valid_from', 'valid_to', 'pension_bracket_base', 'pension_rate_base',
                    'customs_value_includes_eu_to_ua', 'customs_value_includes_auction_fees', 'confirmed_by_broker',
                    'confirmed_at', 'is_verified')
    list_filter = ('confirmed_by_broker',)

    def get_readonly_fields(self, request, obj=None):
        # «Звірено з брокером» removes the «орієнтовний розрахунок» mark - only the admin role can set it.
        fields = list(super().get_readonly_fields(request, obj))
        if not request.user.is_admin_role:
            fields += ['confirmed_by_broker', 'confirmed_at']
        return fields

    fieldsets = (
        ('Період дії', {'fields': ('valid_from', 'valid_to')}),
        ('Пенсійний збір', {'fields': ('pension_bracket_base', 'pension_rate_base')}),
        ('Митна вартість', {'fields': ('customs_value_includes_eu_to_ua', 'customs_value_includes_auction_fees')}),
        ('Віковий коефіцієнт акцизу', {'fields': ('age_coeff_min', 'age_coeff_max', 'age_offset_years')}),
        ('Звірка з брокером', {'fields': ('confirmed_by_broker', 'confirmed_at', 'note', 'is_verified')}),
    )


@admin.register(AnalogPriceEstimate)
class AnalogPriceEstimateAdmin(TariffAdmin):
    list_display = ('make', 'model', 'year_from', 'year_to', 'price_usd', 'source_note', 'valid_from', 'valid_to',
                    'is_verified')
    search_fields = ('make', 'model')


@admin.register(Calculation)
class CalculationAdmin(admin.ModelAdmin):
    """Calculation snapshot - read-only (02-S4): amounts, inputs and rates are not edited."""
    list_display = ('pk', 'user', 'total_full', 'total_without_taxes', 'total_uah', 'is_estimate', 'created_at')
    list_filter = ('is_estimate',)
    readonly_fields = ('user', 'inputs_snapshot', 'rates_snapshot', 'breakdown', 'total_usd', 'total_uah',
                       'is_estimate', 'created_at')
    date_hierarchy = 'created_at'

    @admin.display(description='Разом з податками, USD')
    def total_full(self, obj):
        return obj.breakdown.get('total_usd_full')  # None for a snapshot saved before 10.1

    @admin.display(description='Без акцизу, ПДВ і пенсійного збору, USD', ordering='total_usd')
    def total_without_taxes(self, obj):
        return obj.total_usd

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return bool(request.user.is_superuser)  # snapshot - calculation history, only superuser deletes it


class ActiveNowFilter(admin.SimpleListFilter):
    """«Діють зараз» (2.7): valid_from <= today and valid_to empty or >= today."""
    title = 'Діють зараз'
    parameter_name = 'active_now'

    def lookups(self, request, model_admin):
        return (('yes', 'Так'), ('no', 'Ні'))

    def queryset(self, request, queryset):
        today = timezone.localdate()
        active = queryset.filter(valid_from__lte=today).exclude(valid_to__lt=today)
        if self.value() == 'yes':
            return active
        if self.value() == 'no':
            return queryset.exclude(pk__in=active.values('pk'))
        return queryset


@admin.register(UaDeliveryRate)
class UaDeliveryRateAdmin(TariffAdmin):
    """Delivery in Ukraine (2.7, Q6): an amount or «Уточнюйте»; filled in by the owner."""
    list_display = ('destination', 'eu_port', 'cost_usd', 'quote_on_request', 'sort_order',
                    'valid_from', 'valid_to', 'is_verified')
    list_filter = (ActiveNowFilter, 'quote_on_request')
    ordering = ('sort_order', 'destination')


@admin.register(BrokerServiceFee)
class BrokerServiceFeeAdmin(TariffAdmin):
    """Broker services (2.7, Q6): a fixed amount (by default) or % of the car's auction price."""
    list_display = ('title', 'fee_mode', 'amount_usd', 'percent', 'sort_order', 'valid_from', 'valid_to',
                    'is_verified')
    list_filter = (ActiveNowFilter, 'fee_mode')
    ordering = ('sort_order', 'title')


@admin.register(RepairCostRange)
class RepairCostRangeAdmin(TariffAdmin):
    """Repair by damage type (9.60): empty - the calculator offers only the visitor's own estimate."""
    list_display = ('damage_type', 'min_usd', 'max_usd', 'sort_order', 'valid_from', 'valid_to', 'is_verified')
    list_filter = (ActiveNowFilter,)
    ordering = ('sort_order', 'damage_type')

    def unverified_notice(self) -> str:
        pending = _unverified_active(RepairCostRange, timezone.localdate())
        return (f'Неперевірених діючих оцінок ремонту: {pending}. Розрахунок, де обрано таку оцінку, '
                'позначається як тестовий.') if pending else ''


@admin.register(CalculatorSettings)
class CalculatorSettingsAdmin(admin.ModelAdmin):
    """Calculator texts (2.6): one record, created by a data migration."""
    list_display = ('__str__',)

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not CalculatorSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
