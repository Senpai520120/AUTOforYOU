from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .cache import invalidate
from .models import (
    AuctionFeeTier,
    AuctionFixedFee,
    BrokerServiceFee,
    CalculatorSettings,
    CustomsCalcRule,
    CustomsExciseRate,
    EuToUaDeliveryRate,
    ExchangeRate,
    OceanFreightRate,
    PensionFundBracket,
    RepairCostRange,
    UaDeliveryRate,
    UsLandRoute,
    UsStateRegion,
)


@receiver([post_save, post_delete], sender=AuctionFeeTier)
def _inv_tiers(sender, **kwargs):
    invalidate('tiers')


@receiver([post_save, post_delete], sender=AuctionFixedFee)
def _inv_fixed(sender, **kwargs):
    invalidate('fixed')


@receiver([post_save, post_delete], sender=UsLandRoute)
def _inv_land(sender, **kwargs):
    invalidate('us_land')


@receiver([post_save, post_delete], sender=OceanFreightRate)
def _inv_ocean(sender, **kwargs):
    invalidate('ocean')


@receiver([post_save, post_delete], sender=EuToUaDeliveryRate)
def _inv_eu_to_ua(sender, **kwargs):
    invalidate('eu_to_ua')


@receiver([post_save, post_delete], sender=ExchangeRate)
def _inv_exchange(sender, **kwargs):
    invalidate('exchange')


@receiver([post_save, post_delete], sender=CustomsExciseRate)
def _inv_excise(sender, **kwargs):
    invalidate('excise')


@receiver([post_save, post_delete], sender=PensionFundBracket)
def _inv_pension(sender, **kwargs):
    invalidate('pension')


@receiver([post_save, post_delete], sender=CustomsCalcRule)
def _inv_rules(sender, **kwargs):
    invalidate('rules')


@receiver([post_save, post_delete], sender=CalculatorSettings)
def _inv_settings(sender, **kwargs):
    invalidate('settings')


@receiver([post_save, post_delete], sender=UaDeliveryRate)
def _inv_ua_delivery(sender, **kwargs):
    invalidate('ua_delivery')


@receiver([post_save, post_delete], sender=BrokerServiceFee)
def _inv_broker_fees(sender, **kwargs):
    invalidate('broker_fees')


@receiver([post_save, post_delete], sender=UsStateRegion)
def _inv_us_states(sender, **kwargs):
    invalidate('us_states')


@receiver([post_save, post_delete], sender=RepairCostRange)
def _inv_repair(sender, **kwargs):
    invalidate('repair')
