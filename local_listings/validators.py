"""Field validators of a listing (4.11): pure checks, the server never requests the link."""
import ipaddress
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError

from integrations.validators import VIN_ERROR_MESSAGE, is_valid_vin, normalize_vin

AUCTION_URL_ERROR = 'Посилання на аукціон: лише https-адреса сайту, без логіна й IP.'
AUCTION_HOST_ERROR = 'Цей сайт не входить до списку дозволених аукціонів.'


def validate_vin(value):
    """Format only: the check digit is not guaranteed for European cars."""
    if value and not is_valid_vin(normalize_vin(value)):
        raise ValidationError(VIN_ERROR_MESSAGE)


PLATE_ERROR = 'Держномер: 3-8 літер і цифр, наприклад AA1234BB.'
_PLATE_RE = re.compile(r'[A-Z0-9]{3,8}')
# Ukrainian plates use only the Cyrillic letters that have a Latin twin; one spelling is stored.
_PLATE_TWINS = str.maketrans('АВЕІКМНОРСТХ', 'ABEIKMHOPCTX')


def normalize_plate(raw) -> str:
    return re.sub(r'[\s-]', '', str(raw or '')).upper().translate(_PLATE_TWINS)


def validate_plate(value):
    """Loose on purpose: personal and old-format plates are allowed."""
    if value and not _PLATE_RE.fullmatch(normalize_plate(value)):
        raise ValidationError(PLATE_ERROR)


# «85,000», «85.000,50», «1'250'000»: the same separator before every three digits means thousands, not a fraction.
_THOUSANDS_RE = re.compile(r"([1-9]\d{0,2}(?:([.,'])\d{3})(?:\2\d{3})*)(?:(?!\2)[.,](\d{1,2}))?")


def plain_number(raw: str) -> str:
    """A typed number as the API reads it: «12 500,50» -> «12500.50», «85,000» -> «85000».

    What is not a number comes back almost as typed, for the serializer to refuse with its own text.
    """
    text = re.sub(r'\s', '', raw)
    if match := _THOUSANDS_RE.fullmatch(text):
        whole, _, cents = match.groups()
        return re.sub(r'\D', '', whole) + (f'.{cents}' if cents else '')
    return text.replace(',', '.')


# Kei cars start at about 0,66 l, the biggest passenger engines end near 8,4 l.
ENGINE_CC_MIN, ENGINE_CC_MAX = 500, 10_000
ENGINE_VOLUME_ERROR = "Вкажіть об'єм двигуна в літрах від 0,5 до 10, наприклад 1,6."


def validate_engine_cc(value):
    if value and not ENGINE_CC_MIN <= value <= ENGINE_CC_MAX:
        raise ValidationError(ENGINE_VOLUME_ERROR)


def engine_volume_to_cc(raw: str) -> int:
    """A typed volume in cm³: «1,6» and «1.6» are litres, a number as big as «1598» is already cm³.

    The same rule as `parseEngineVolume` of the site (frontend/lib/engine-volume.ts).
    """
    try:
        number = Decimal(re.sub(r'\s|л\.?$', '', raw).replace(',', '.'))
    except InvalidOperation:
        raise ValidationError(ENGINE_VOLUME_ERROR) from None
    if not number.is_finite() or not 0 < number <= ENGINE_CC_MAX:
        raise ValidationError(ENGINE_VOLUME_ERROR)
    cc = number if number >= ENGINE_CC_MIN else number * 1000
    return int(cc.to_integral_value(ROUND_HALF_UP))


def format_litres(cc: int) -> str:
    """1598 -> «1,6»."""
    return str((Decimal(cc) / 1000).quantize(Decimal('0.1'), ROUND_HALF_UP)).replace('.', ',')


def _public_host(url: str) -> str:
    """Host of a safe public https link, '' for anything else."""
    if any(ch.isspace() or ord(ch) < 32 for ch in url) or '\\' in url:
        return ''
    try:
        parts = urlsplit(url)
        host = (parts.hostname or '').rstrip('.')
    except ValueError:
        return ''
    if parts.scheme != 'https' or '@' in parts.netloc:
        return ''
    labels = host.split('.')
    # one label (localhost, decimal IP) and a numeric last label (127.1) are not public site names
    if len(labels) < 2 or not all(labels) or labels[-1].isdigit() or labels[-1].lower().startswith('0x'):
        return ''
    if labels[-1] in ('localhost', 'local', 'internal'):
        return ''
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return host
    return ''


def validate_auction_url(value):
    """https link to a public host; when the admin listed auction domains - only those and their subdomains."""
    if not value:
        return
    host = _public_host(value)
    if not host:
        raise ValidationError(AUCTION_URL_ERROR)

    from .models import AuctionHost

    allowed = list(AuctionHost.objects.values_list('domain', flat=True))
    if allowed and not any(host == domain or host.endswith(f'.{domain}') for domain in allowed):
        raise ValidationError(AUCTION_HOST_ERROR)
