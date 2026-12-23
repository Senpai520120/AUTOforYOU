from django.conf import settings
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from core.modules import module_enabled
from listings.models import Listing
from listings.permissions import can_view_wholesale
from local_listings.models import LocalListing
from local_listings.services import public_price_rows

from .models import Favorite

UNAVAILABLE_TEXT = 'Оголошення більше недоступне'
_MAX_ID = 2**31 - 1


def is_local_visible(listing) -> bool:
    """Public catalog rule: active and not expired (blocked/deleted/hidden/pending/sold/... are not visible)."""
    if listing is None or listing.status != LocalListing.Status.ACTIVE:
        return False
    return listing.expires_at is None or listing.expires_at > timezone.now()


def is_imported_visible(listing, user) -> bool:
    """Import-catalog rule: needs LOTS_ENABLED; wholesale only for what `ListingListView` shows to this user."""
    if listing is None or listing.is_hidden or not module_enabled('lots'):
        return False
    if listing.channel == Listing.Channel.RETAIL:
        return True
    return module_enabled('b2b') and can_view_wholesale(user)


class FavoriteTargetSerializer(serializers.Serializer):
    """Input for POST/DELETE/status: both fields are required; garbage -> 400."""
    listing_type = serializers.ChoiceField(choices=['local', 'imported'])
    listing_id = serializers.IntegerField(min_value=1, max_value=_MAX_ID)


def price_drop(favorite) -> dict | None:
    """9.14: how much cheaper the ad is than the public price it had when it was added to favorites.

    Same threshold as the 9.7 badge. Only private ads keep a price history; currencies are never converted.
    """
    listing = favorite.local_listing
    if listing is None:
        return None
    rows = public_price_rows(listing)  # newest first
    if not rows or (rows[0].price, rows[0].currency) != (listing.price, listing.currency):
        return None  # the history cannot vouch for the current price
    seen = next((row for row in rows if row.published_at <= favorite.created_at), None)
    if seen is None or seen.currency != listing.currency:
        return None
    difference = seen.price - listing.price
    if difference <= 0 or difference * 100 < seen.price * int(settings.LOCAL_LISTING_PRICE_DROP_MIN_PERCENT):
        return None
    return {
        'old_price': f'{seen.price:.2f}', 'new_price': f'{listing.price:.2f}',
        'difference': f'{difference:.2f}', 'currency': listing.currency,
    }


class PriceDropSerializer(serializers.Serializer):
    old_price = serializers.CharField()
    new_price = serializers.CharField()
    difference = serializers.CharField()
    currency = serializers.CharField()


class FavoriteSerializer(serializers.ModelSerializer):
    listing_type = serializers.SerializerMethodField()
    listing_id = serializers.SerializerMethodField()
    title = serializers.SerializerMethodField()
    url = serializers.SerializerMethodField()
    price = serializers.SerializerMethodField()
    currency = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()
    unavailable = serializers.SerializerMethodField()
    availability = serializers.SerializerMethodField()
    price_drop = serializers.SerializerMethodField()

    class Meta:
        model = Favorite
        fields = [
            'id', 'listing_type', 'listing_id', 'unavailable', 'title', 'url', 'price', 'currency', 'image_url',
            'availability', 'created_at', 'price_drop',
        ]

    def _unavailable(self, obj) -> bool:
        # needs request in context (the view passes it): visibility of an imported lot depends on the user
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if obj.local_listing_id:
            return not is_local_visible(obj.local_listing)
        return not is_imported_visible(obj.imported_listing, user)

    def get_unavailable(self, obj):
        return self._unavailable(obj)

    def to_representation(self, instance):
        if self._unavailable(instance):
            # decided first: no title/price/photo is computed (no extra queries) and nothing leaks (05-S7)
            return {
                'id': instance.pk,
                'listing_type': self.get_listing_type(instance),
                'listing_id': self.get_listing_id(instance),
                'unavailable': True,
                'unavailable_text': UNAVAILABLE_TEXT,
                'created_at': self.fields['created_at'].to_representation(instance.created_at),
            }
        return super().to_representation(instance)

    def get_availability(self, obj) -> str:
        # An imported lot gone at its source keeps its card here, with a mark (11.8).
        return obj.imported_listing.availability if obj.imported_listing else 'active'

    @extend_schema_field(PriceDropSerializer(allow_null=True))
    def get_price_drop(self, obj):
        return price_drop(obj)

    def get_listing_type(self, obj):
        return 'local' if obj.local_listing_id else 'imported'

    def get_listing_id(self, obj):
        return obj.local_listing_id or obj.imported_listing_id

    def get_title(self, obj):
        if obj.local_listing:
            ll = obj.local_listing
            return f'{ll.make} {ll.model} {ll.year}'
        if obj.imported_listing:
            v = obj.imported_listing.vehicle
            return f'{v.make} {v.model} {v.year}'
        return ''

    def get_url(self, obj):
        if obj.local_listing_id:
            return f'/local/{obj.local_listing_id}'
        if obj.imported_listing_id:
            return f'/listings/{obj.imported_listing_id}'
        return '/'

    def get_price(self, obj):
        if obj.local_listing:
            return obj.local_listing.price
        if obj.imported_listing:
            return obj.imported_listing.price
        return None

    def get_currency(self, obj):
        if obj.local_listing:
            return obj.local_listing.currency
        if obj.imported_listing:
            return obj.imported_listing.currency
        return None

    def _photo_url(self, imgs):
        """URL string of the primary (else first) photo; an ImageFieldFile is not JSON-serializable."""
        primary = next((i for i in imgs if i.is_primary), None) or (imgs[0] if imgs else None)
        if primary is None:
            return None
        if primary.image:
            request = self.context.get('request')
            url = primary.image.url
            return request.build_absolute_uri(url) if request else url
        return getattr(primary, 'source_url', None) or None

    def get_image_url(self, obj):
        try:
            if obj.local_listing:
                return self._photo_url(obj.local_listing.images.all())
            if obj.imported_listing:
                return self._photo_url(obj.imported_listing.vehicle.images.all())
        except Exception:
            return None
        return None
