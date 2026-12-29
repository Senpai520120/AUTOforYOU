"""Limits of every number and text a visitor may send: the last good value passes, the next one is an error, never a 500.
Neither the migrations check nor openapi.yaml notices a change here when several fields share one component."""
from datetime import timedelta
from decimal import Decimal

from django.test import SimpleTestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.fields import empty

from core.monitoring_views import ClientErrorSerializer
from deals.serializers import ProposeDealSerializer, ReviewCreateSerializer
from favorites.serializers import FavoriteTargetSerializer
from integrations.serializers import LotDataSerializer
from listings.serializers import ListingFilterSerializer
from local_listings.models import City, Region
from local_listings.serializers import LocalListingQuerySerializer
from messaging.serializers import SendMessageSerializer, StartConversationSerializer, StartDirectSerializer
from payments.serializers import LiqPayCheckoutSerializer
from services.models import ProReview
from site_settings.models import SiteSettings
from telegram_bot.models import TelegramLinkToken
from users.models import CustomUser

BIGGEST_ID = 2 ** 31 - 1

NUMBERS = (
    (LocalListingQuerySerializer, ('model_id', 'region', 'city'), 1, BIGGEST_ID),
    (LocalListingQuerySerializer, ('year_min', 'year_max'), 0, 9999),
    (LocalListingQuerySerializer, ('mileage_max',), 0, 10_000_000),
    (LocalListingQuerySerializer, ('engine_power_min', 'engine_power_max'), 0, 10_000),
    (LocalListingQuerySerializer, ('engine_cc_min', 'engine_cc_max'), 0, 100_000),
    (ListingFilterSerializer, ('year_min', 'year_max'), 1900, 2100),
    (LotDataSerializer, ('mileage_km',), 0, 2_000_000),
    (LotDataSerializer, ('engine_cc',), 0, 10_000),
    (LotDataSerializer, ('year',), 1950, None),
    (ProposeDealSerializer, ('listing_id',), 1, BIGGEST_ID),
    (ReviewCreateSerializer, ('rating',), 1, 5),
    (FavoriteTargetSerializer, ('listing_id',), 1, BIGGEST_ID),
    (StartConversationSerializer, ('listing_id',), 1, None),
)
TEXTS = (
    (LocalListingQuerySerializer, ('make', 'model', 'search'), 100),
    (ListingFilterSerializer, ('make', 'model'), 50),
    (ListingFilterSerializer, ('damage',), 100),
    (LotDataSerializer, ('make', 'model', 'lot_number'), 50),
    (LotDataSerializer, ('damage_type',), 100),
    (StartConversationSerializer, ('text',), 2000),
    (SendMessageSerializer, ('text',), 2000),
    (StartDirectSerializer, ('text',), 2000),
    (LiqPayCheckoutSerializer, ('description',), 255),
    (ClientErrorSerializer, ('message',), 500),
    (ClientErrorSerializer, ('digest',), 100),
    (ClientErrorSerializer, ('path',), 300),
)
PRICES = (  # digits before the point
    (LocalListingQuerySerializer, ('price_min', 'price_max'), 13),
    (ListingFilterSerializer, ('min_price', 'max_price'), 10),
    (LotDataSerializer, ('price', 'final_bid'), 10),
)
MAY_BE_EMPTY = (
    (LotDataSerializer, ('lot_number', 'damage_type')), (ReviewCreateSerializer, ('text',)), (SendMessageSerializer, ('text',)),
    (LiqPayCheckoutSerializer, ('description',)), (ClientErrorSerializer, ('digest', 'path')),
)


class InputLimitTests(SimpleTestCase):
    def check(self, serializer, name, good, bad):
        field = serializer().fields[name]
        for value in good:
            with self.subTest(serializer=serializer.__name__, field=name, good=str(value)[:30]):
                field.run_validation(value)
        for value in bad:
            with self.subTest(serializer=serializer.__name__, field=name, bad=str(value)[:30]), self.assertRaises(ValidationError):
                field.run_validation(value)

    def test_numbers(self):
        for serializer, names, least, most in NUMBERS:
            for name in names:
                self.check(serializer, name, [least] + ([most] if most else []), [least - 1] + ([most + 1] if most else []))

    def test_texts(self):
        for serializer, names, most in TEXTS:
            for name in names:
                self.check(serializer, name, ['x', 'x' * most], ['x' * (most + 1)])

    def test_prices(self):
        for serializer, names, digits in PRICES:
            for name in names:
                self.check(serializer, name, ['0', '0.01', '9' * digits + '.99'], ['-0.01', '0.001', '9' * (digits + 1), 'NaN'])

    def test_what_may_be_left_out(self):
        for serializer, names in MAY_BE_EMPTY:
            for name in names:
                self.check(serializer, name, ['', empty], [None])

    def test_spaces_are_not_a_message(self):
        for serializer in (StartConversationSerializer, StartDirectSerializer):
            self.check(serializer, 'text', [], ['', '   '])
            self.assertEqual(serializer().fields['text'].run_validation(' x '), 'x')


class PropertyTests(SimpleTestCase):
    """Read as a value: without its decorator a method is always true, so a check of it would let everybody in."""

    def test_values(self):
        user, now = CustomUser(role=CustomUser.Role.MODERATOR), timezone.localdate()
        self.assertIs(user.is_moderator, True)
        self.assertIs(CustomUser().is_moderator, False)
        self.assertIs(SiteSettings().owner_configured, False)
        site = SiteSettings(announcement_text=' x ', announcement_until=now)
        self.assertEqual(site.current_announcement, 'x')
        site.announcement_until = now - timedelta(days=1)
        self.assertEqual(site.current_announcement, '')
        self.assertEqual(ProReview(quality=5, politeness=4, punctuality=4).score, Decimal('4.33'))
        self.assertEqual(City(name='Бар', district_name='', region=Region(pk=1, name='Вінницька')).label, 'Бар · Вінницька')
        self.assertEqual(TelegramLinkToken().hash_token('x'), TelegramLinkToken.hash_token('x'))
