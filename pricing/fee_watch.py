"""Weekly comparison of our auction fees with an independent calculator (9.51). It reads only and changes no rate.

Neither Copart nor IAA has an API for fees, so the free API of auctionfeescalculator.com is asked for the total fee at
the start of every price step. The service is private and may be wrong: a difference is a reason to open the page of the
auction, not a new rate.
"""
import json
import logging
import time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

import httpx
from django.conf import settings
from django.utils import timezone

from integrations.base import http_timeout

from . import cache as pricing_cache
from .calculator import calc_auction_fees, lookup_fixed_fees, lookup_tier

logger = logging.getLogger(__name__)

MEMBER_TYPE = 'public'
TITLE_TYPE = 'salvage'  # the only kind of title the service knows
PAUSE_SECONDS = 2.1     # the service answers 429 above about 30 requests a minute
OPEN_STEP_OFFSET = 1000  # the last step is a percentage: its start alone would hide a wrong percentage
SHOWN_DIFFERENCES = 5


@dataclass(frozen=True)
class Grid:
    auction: str
    payment_type: str
    service_payment: str
    service_vehicle: str
    # Charged by the service and absent from our tables: mailing of the title (Copart), environmental fee (IAA).
    known_extra: Decimal


GRIDS = (
    Grid('copart', 'secured', 'secured', 'standard', Decimal('20')),
    Grid('copart', 'unsecured', 'unsecured', 'standard', Decimal('20')),
    Grid('iaai', 'secured', 'standard', 'non-licensed', Decimal('15')),
)
SOURCE_PAGES = {
    'copart': 'https://www.copart.com/content/us/en/member-fees-us-non-licensed',
    'iaai': 'https://www.iaai.com/marketing/standard-iaa-non-licensed-buyer-fees',
}
AUCTION_NAMES = {'copart': 'Copart', 'iaai': 'IAAI'}


class FeeServiceError(Exception):
    """The service gave no usable answer, or there is nothing of ours to compare."""


@dataclass(frozen=True)
class Difference:
    grid: Grid
    bid: int
    ours: Decimal
    theirs: Decimal


def _service_fee(client: httpx.Client, grid: Grid, bid: int) -> Decimal:
    response = client.post(settings.FEE_CHECK_API_URL, json={
        'auction': grid.auction, 'bidAmount': bid, 'bidType': 'online', 'bidPay': grid.service_payment,
        'bidVehicle': grid.service_vehicle, 'volume': 'low',
    })
    response.raise_for_status()
    try:
        fee = Decimal(str(json.loads(response.text, parse_float=Decimal)['quote']['auctionFees']['auctionFee']))
    except (ValueError, KeyError, TypeError, InvalidOperation) as exc:
        raise FeeServiceError('unreadable answer') from exc
    if not fee.is_finite() or fee <= 0:
        raise FeeServiceError('fee is not a positive number')
    return fee


def _our_fee(tiers, fixed_fees, grid: Grid, bid: int, on_date: date) -> Decimal | None:
    tier = lookup_tier(tiers, grid.auction, bid, MEMBER_TYPE, grid.payment_type, TITLE_TYPE, on_date)
    if tier is None:
        return None
    return calc_auction_fees(Decimal(bid), tier, lookup_fixed_fees(fixed_fees, grid.auction, TITLE_TYPE, on_date, bid)).total


def _bids(tiers, grid: Grid, on_date: date) -> list[int]:
    """One whole-dollar price inside every step that is in force."""
    bids = set()
    for tier in tiers:
        if (tier.auction, tier.member_type, tier.payment_type) != (grid.auction, MEMBER_TYPE, grid.payment_type):
            continue
        bid = max(1, int(tier.bid_min)) + (OPEN_STEP_OFFSET if tier.bid_max is None else 0)
        if lookup_tier([tier], grid.auction, bid, MEMBER_TYPE, grid.payment_type, TITLE_TYPE, on_date):
            bids.add(bid)
    return sorted(bids)


def compare_with_service(on_date: date | None = None) -> tuple[int, list[Difference]]:
    """Returns how many prices were compared and the differences. FeeServiceError or httpx.HTTPError: no result."""
    on_date = on_date or timezone.localdate()
    tiers, fixed_fees = pricing_cache.get_auction_fee_tiers(), pricing_cache.get_auction_fixed_fees()
    compared, differences = 0, []
    with httpx.Client(timeout=http_timeout()) as client:
        for grid in GRIDS:
            bids = _bids(tiers, grid, on_date)
            if not bids:
                raise FeeServiceError(f'no active fees of ours: {grid.auction}/{grid.payment_type}')
            for bid in bids:
                if compared:
                    time.sleep(PAUSE_SECONDS)
                ours = _our_fee(tiers, fixed_fees, grid, bid, on_date)
                theirs = _service_fee(client, grid, bid) - grid.known_extra
                compared += 1
                if ours != theirs:
                    differences.append(Difference(grid, bid, ours, theirs))
    return compared, differences


def difference_text(compared: int, differences: list[Difference]) -> str:
    lines = [f'⚠ AUTOforYOU: збори аукціонів розійшлися з незалежним калькулятором: {len(differences)} з {compared}.']
    for d in differences[:SHOWN_DIFFERENCES]:
        lines.append(f'• {AUCTION_NAMES[d.grid.auction]} ({d.grid.payment_type}), ставка ${d.bid}: '
                     f'у нас ${d.ours}, там ${d.theirs}')
    if len(differences) > SHOWN_DIFFERENCES:
        lines.append(f'…і ще {len(differences) - SHOWN_DIFFERENCES}.')
    lines.append('Ціни на сайті не змінено. Звірте зі сторінкою аукціону:')
    lines.extend(SOURCE_PAGES[a] for a in dict.fromkeys(d.grid.auction for d in differences))
    return '\n'.join(lines)


FAILURE_TEXT = ('⚠ AUTOforYOU: щотижнева звірка зборів Copart та IAAI не вдалася, сервіс не дав відповіді. '
                'Ціни на сайті не змінено. Наступна спроба за тиждень; якщо це повториться, звірте збори вручну.')
