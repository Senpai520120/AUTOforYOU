# Runs in the code of BASE_REF (scripts/check_upgrade.sh pipes it into `manage.py shell`): records of the main models
# that the e2e_seed of that version does not create. Use only fields that exist there. The figures are made up.
from decimal import Decimal

from django.contrib.auth import get_user_model

from payments.models import Payment
from pricing.models import Calculation

buyer = get_user_model().objects.get(email='buyer@e2e.test')
Calculation.objects.create(
    user=buyer, inputs_snapshot={'note': '[E2E] upgrade check'}, rates_snapshot={'rate': '1.2300'},
    breakdown={'total_usd': '1234.56'}, total_usd=Decimal('1234.56'), total_uah=Decimal('51234.78'),
)
Payment.objects.create(user=buyer, order_id='E2E-UPGRADE-1', amount=Decimal('12.34'), currency='UAH')
