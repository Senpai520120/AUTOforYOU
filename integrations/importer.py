"""
Сервис импорта лота в доменные модели.

Принимает проверенный dict (providers.normalize_lot) и создаёт/обновляет Vehicle (по VIN) и Listing.
Повторный импорт того же VIN не плодит дублей ни при каком статусе объявления.
Ссылки на фото сохраняются только для источника с разрешёнными фото (LotSource.photos_allowed).
"""
from django.db import transaction

from listings.lifecycle import mark_active
from listings.models import Listing
from telegram_bot.channel import suppress_autopost
from vehicles.catalog import canonical_make_name
from vehicles.models import Vehicle, VehicleImage

# A sold listing keeps the price it was sold at.
_REPRICEABLE = (Listing.ListingStatus.IN_TRANSIT, Listing.ListingStatus.IN_STOCK)


@transaction.atomic
def import_lot(lot_data: dict, seller, photo_source=None, new_vehicle: bool = False) -> tuple:
    """
    photo_source: a LotSource allowed to show photos; without it no photo link is stored.
    new_vehicle: never touch an existing vehicle; IntegrityError if the VIN is taken.

    Returns:
        (vehicle, listing, listing_created: bool)

    Raises:
        ValueError: если lot_data содержит поле 'error' или в нём нет цены.
    """
    if lot_data.get('error'):
        raise ValueError(lot_data['error'])
    price = lot_data.get('price') or lot_data.get('final_bid')
    if not price:
        raise ValueError('Не вказано ціну')

    fields = {
        'make': canonical_make_name(lot_data['make']),
        'model': lot_data['model'],
        'year': lot_data['year'],
        'engine_cc': lot_data['engine_cc'],
        'fuel_type': lot_data['fuel_type'],
        'mileage_km': lot_data['mileage_km'],
        'damage_type': lot_data.get('damage_type', ''),
        'source_auction': lot_data.get('auction') or Vehicle.SourceAuction.OTHER,
        'lot_number': lot_data.get('lot_number', ''),
    }
    if new_vehicle:
        vehicle = Vehicle.objects.create(vin=lot_data['vin'], **fields)
    else:
        # update_or_create locks the row, so two imports of one VIN cannot both create a listing.
        vehicle, _ = Vehicle.objects.update_or_create(vin=lot_data['vin'], defaults=fields)

    if photo_source:
        _store_photos(vehicle, lot_data.get('photos') or [], photo_source)

    listing = Listing.objects.filter(vehicle=vehicle).order_by('-created_at', '-pk').first()
    if listing is None:
        # Imported lots are never autoposted to the Telegram channel (task 5.2, 07-Q14).
        with suppress_autopost():
            listing = Listing.objects.create(
                vehicle=vehicle,
                seller=seller,
                price=price,
                currency=Listing.Currency.USD,
                channel=Listing.Channel.RETAIL,
                status=Listing.ListingStatus.IN_TRANSIT,
            )
        return vehicle, listing, True

    # Entered again: a lot marked as gone is offered once more (a sold one stays sold).
    if mark_active(listing.pk):
        listing.refresh_from_db()
    if listing.status in _REPRICEABLE and listing.price != price:
        listing.price = price
        listing.save(update_fields=['price', 'updated_at'])
    return vehicle, listing, False


def _store_photos(vehicle, urls, source) -> None:
    """Links only: the files are never downloaded or altered."""
    max_length = VehicleImage._meta.get_field('source_url').max_length
    valid = [url for url in urls if url.startswith('https://') and len(url) <= max_length]
    for index, url in enumerate(valid):
        VehicleImage.objects.get_or_create(
            vehicle=vehicle, source_url=url, defaults={'is_primary': index == 0, 'lot_source': source},
        )
