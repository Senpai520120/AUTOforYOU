"""What the private ads and dealer tools hold about a person, erased with the account (users.services.anonymize_user)."""
from .models import DealerFeed, DealerPage, ListingRegistryCheck, ListingStatusChange, LocalListing, LocalListingImage
from .status import Trigger, change_status_bulk


def erase_dealer_data(user) -> None:
    DealerFeed.objects.filter(user=user).delete()  # the address of the file may hold a key; its rows go with it
    DealerPage.objects.filter(user=user).delete()  # name, texts and logo are the dealer's own


def erase_ads(user) -> list[str]:
    """Archive the ads without personal data. Returns the photo files to delete after the commit.

    Call inside the caller's transaction.
    """
    from deals.services import cancel_deals_of
    from telegram_bot.channel import on_local_listings_bulk_status

    cancel_deals_of(user.pk)
    # Ads go to the archive (hidden; task 4.3 turns them into deleted by owner.deleted_at).
    # Photos are removed altogether: they show plates and homes.
    images = LocalListingImage.objects.filter(listing__owner=user)
    files = [img.image.name for img in images if img.image]
    images.delete()
    on_local_listings_bulk_status(  # 5.3b: a sold ad keeps its post until here; update() sends no signals
        list(LocalListing.objects.filter(owner=user).only('pk', 'status', 'owner')), LocalListing.Status.HIDDEN)
    ListingRegistryCheck.objects.filter(listing__owner=user).delete()  # says «wanted», keyed by the plate
    ListingStatusChange.objects.filter(listing__owner=user).update(reason='')  # free text about the person
    change_status_bulk(
        LocalListing.objects.filter(owner=user), LocalListing.Status.HIDDEN, Trigger.ANONYMIZE,
        contact_phone='', description='', has_contact_in_text=False,
        blocked_reason='', rejection_reason='',  # a moderator's free text, the same as in the journal
        # VIN and plate lead to the person; the auction link and the exchange wish may repeat them
        vin='', show_vin=False, plate_number='', show_plate=False,
        external_id='',  # the seller's own numbering may carry a name or a phone
        import_origin='', imported_from_usa=False,
        auction_history_url='', exchange_note='',
        referrer='', entry_page_url='',  # visit source (2.14): UTM holds no personal data and stays
    )
    return files
