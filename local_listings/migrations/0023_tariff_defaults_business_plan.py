from decimal import Decimal

from django.db import migrations

# renew_30 (49 -> 0) is NOT changed here: CheckConstraint promotiontariff_price_gt_0 forbids price 0, and the RENEW
# tariff is inactive anyway (renewal is free, 0019/4.3a). Needs an owner decision (relax the constraint or leave it).
# code -> (old seed price from 0004, new default from the business plan). is_confirmed, active, duration stay untouched.
PRICES = {
    'bump_once': (Decimal('29.00'), Decimal('25.00')),
    'top_7': (Decimal('99.00'), Decimal('79.00')),
    'top_30': (Decimal('299.00'), Decimal('199.00')),
}


def _shift(apps, index_from, index_to):
    Tariff = apps.get_model('local_listings', 'PromotionTariff')
    for code, prices in PRICES.items():
        # Only rows still at the previous value: a price edited by the owner is never overwritten.
        Tariff.objects.filter(code=code, price=prices[index_from]).update(price=prices[index_to])


def apply_defaults(apps, schema_editor):
    _shift(apps, 0, 1)


def restore_defaults(apps, schema_editor):
    _shift(apps, 1, 0)


class Migration(migrations.Migration):
    dependencies = [('local_listings', '0022_promotiontariff_is_confirmed')]
    operations = [migrations.RunPython(apply_defaults, restore_defaults)]
