"""Calculator inputs shared by the calculator API, the estimate on an ad and the landing pages."""
from django.conf import settings

# Defaults of hidden tariff parameters - one source (02-C11): for both the calculation and /rates/.
FORM_DEFAULTS = {
    'member_type': getattr(settings, 'AUCTION_DEFAULT_MEMBER_TYPE', 'broker'),
    'payment_type': 'secured',
    'title_type': 'salvage',
}

# The general estimate route: taken while nobody has chosen an auction state or a port. One source for the
# API, the calculator form (/rates/) and the model pages' owner, so one car costs the same everywhere.
ROUTE_DEFAULTS = {'auction_location': 'general', 'us_port': 'houston', 'eu_port': 'klaipeda'}


def inputs_snapshot(data) -> dict:
    """Snapshot of inputs (02-Q9): Decimal as a string, dates as ISO, None stays None."""
    def conv(value):
        if value is None or isinstance(value, (bool, int, str)):
            return value
        return str(value)  # Decimal -> '5000.00', date -> ISO 'YYYY-MM-DD'
    return {k: conv(v) for k, v in data.items()}
