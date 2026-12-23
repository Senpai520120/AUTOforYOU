"""Field validators of a listing (4.11): pure checks, the server never requests the link."""
import ipaddress
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError

from integrations.validators import VIN_ERROR_MESSAGE, is_valid_vin, normalize_vin

AUCTION_URL_ERROR = 'Посилання на аукціон: лише https-адреса сайту, без логіна й IP.'
AUCTION_HOST_ERROR = 'Цей сайт не входить до списку дозволених аукціонів.'


def validate_vin(value):
    """Format only: the check digit is not guaranteed for European cars."""
    if value and not is_valid_vin(normalize_vin(value)):
        raise ValidationError(VIN_ERROR_MESSAGE)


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
