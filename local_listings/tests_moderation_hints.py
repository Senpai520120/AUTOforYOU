"""9.3: hints for the moderator of private ads."""
import shutil
import tempfile
from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from local_listings.models import LocalListing, LocalListingImage, ModerationHintSettings
from local_listings.moderation_hints import collect_hints
from tests.factories import make_local_listing, make_photo, make_user

_MEDIA = tempfile.mkdtemp()
_VIN = '1HGCM82633A004352'
_PENDING = LocalListing.Status.PENDING


def _configure(**kw):
    config = ModerationHintSettings.load()
    for name, value in kw.items():
        setattr(config, name, value)
    config.save()


def _hints(listing):
    return collect_hints([LocalListing.objects.select_related('owner').get(pk=listing.pk)])[listing.pk]


def _ad(owner=None, status=_PENDING, **kw):
    return make_local_listing(owner or make_user(), status=status, **kw)


class StopWordTests(TestCase):
    def test_word_in_description(self):
        _configure(stop_words='передоплата')
        listing = _ad(description='Потрібна ПЕРЕДОПЛАТА на карту')
        self.assertEqual(_hints(listing), ['Стоп-слова в тексті: передоплата'])

    def test_word_in_title(self):
        _configure(stop_words='toyota')
        self.assertEqual(_hints(_ad()), ['Стоп-слова в тексті: toyota'])

    def test_part_of_a_word_does_not_match(self):
        _configure(stop_words='рата')
        self.assertEqual(_hints(_ad(description='Витрата пального мала')), [])

    def test_longer_word_does_not_match_without_star(self):
        _configure(stop_words='передоплат')
        self.assertEqual(_hints(_ad(description='передоплата')), [])

    def test_star_matches_any_ending(self):
        _configure(stop_words='передоплат*')
        self.assertEqual(_hints(_ad(description='без передоплати ніяк')), ['Стоп-слова в тексті: передоплат'])

    def test_empty_list_and_lone_star_are_off(self):
        _configure(stop_words='\n  \n*\n')
        self.assertEqual(_hints(_ad(description='будь-який текст')), [])


class VinTests(TestCase):
    def test_two_pending_ads_with_the_same_vin(self):
        first, second = _ad(vin=_VIN), _ad(vin=_VIN)
        self.assertEqual(_hints(first), [f'Той самий VIN в оголошенні на модерації: #{second.pk}'])
        self.assertEqual(_hints(second), [f'Той самий VIN в оголошенні на модерації: #{first.pk}'])

    def test_active_ad_with_same_vin(self):
        other = _ad(status=LocalListing.Status.ACTIVE, vin=_VIN)
        self.assertEqual(_hints(_ad(vin=_VIN)), [f'Той самий VIN в активному оголошенні: #{other.pk}'])

    def test_inactive_ad_is_ignored(self):
        _ad(status=LocalListing.Status.SOLD, vin=_VIN)
        self.assertEqual(_hints(_ad(vin=_VIN)), [])

    def test_the_ad_itself_is_ignored(self):
        self.assertEqual(_hints(_ad(status=LocalListing.Status.ACTIVE, vin=_VIN)), [])

    def test_switched_off(self):
        _configure(check_vin_duplicates=False)
        _ad(status=LocalListing.Status.ACTIVE, vin=_VIN)
        self.assertEqual(_hints(_ad(vin=_VIN)), [])

    def test_long_list_is_cut(self):
        ids = [_ad(status=LocalListing.Status.ACTIVE, vin=_VIN).pk for _ in range(6)]
        shown = ', '.join(f'#{pk}' for pk in ids[:5])
        self.assertEqual(_hints(_ad(vin=_VIN)), [f'Той самий VIN в активному оголошенні: {shown} та ще 1'])


@override_settings(MEDIA_ROOT=_MEDIA)
class PhotoTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_MEDIA, ignore_errors=True)

    def _with_photo(self, owner=None, seed=5, **kw):
        listing = _ad(owner, **kw)
        LocalListingImage.objects.create(listing=listing, image=make_photo(seed=seed))
        return listing

    def test_same_photo_of_another_user(self):
        other = self._with_photo(status=LocalListing.Status.SOLD)
        self.assertEqual(_hints(self._with_photo()),
                         [f'Те саме фото в оголошенні іншого користувача: #{other.pk}'])

    def test_own_photo_in_another_ad_is_fine(self):
        owner = make_user()
        self._with_photo(owner)
        self.assertEqual(_hints(self._with_photo(owner)), [])

    def test_another_photo_is_fine(self):
        self._with_photo(seed=6)
        self.assertEqual(_hints(self._with_photo()), [])

    def test_each_ad_of_a_page_gets_only_its_own_matches(self):
        self._with_photo(seed=5)
        first, second = self._with_photo(seed=5), self._with_photo(seed=6)
        page = LocalListing.objects.select_related('owner').filter(pk__in=[first.pk, second.pk])
        self.assertEqual(collect_hints(page)[second.pk], [])

    def test_switched_off(self):
        _configure(check_photo_duplicates=False)
        self._with_photo()
        self.assertEqual(_hints(self._with_photo()), [])


class PriceTests(TestCase):
    def setUp(self):
        _configure(price_below_percent=30, price_min_sample=3)

    def _market(self, *prices, **kw):
        for price in prices:
            _ad(status=kw.pop('status', LocalListing.Status.ACTIVE), price=price, currency='USD', **kw)

    def _priced(self, price, owner=None, **kw):
        return _ad(owner, price=price, currency='USD', **kw)

    def test_cheap_ad(self):
        self._market('9000', '10000', '20000')
        self.assertEqual(_hints(self._priced('6000')),
                         ['Ціна на 40% нижча за медіану $10000 (схожих оголошень: 3)'])

    def test_exactly_at_the_threshold_is_fine(self):
        self._market('10000', '10000', '10000')
        self.assertEqual(_hints(self._priced('7000')), [])

    def test_small_sample_says_nothing(self):
        self._market('10000', '10000')
        self.assertEqual(_hints(self._priced('1000')), [])

    def test_zero_percent_is_off(self):
        _configure(price_below_percent=0)
        self._market('10000', '10000', '10000')
        self.assertEqual(_hints(self._priced('1000')), [])

    def test_zero_sample_is_off(self):
        _configure(price_min_sample=0)
        self._market('10000', '10000', '10000')
        self.assertEqual(_hints(self._priced('1000')), [])

    def test_only_similar_ads_are_compared(self):
        self._market('10000', '10000')
        for kw in ({'year': 2019}, {'condition': 'damaged'}, {'model': 'Corolla'}, {'status': _PENDING}):
            self._market('10000', **kw)
        self.assertEqual(_hints(self._priced('1000')), [])

    def test_year_range_widens_the_sample(self):
        _configure(price_year_range=1)
        self._market('10000', '10000')
        self._market('10000', year=2019)
        self.assertEqual(_hints(self._priced('5000')),
                         ['Ціна на 50% нижча за медіану $10000 (схожих оголошень: 3)'])

    def test_own_ads_are_not_the_market(self):
        owner = make_user()
        self._market('10000', '10000')
        self._priced('10000', owner, status=LocalListing.Status.ACTIVE)
        self.assertEqual(_hints(self._priced('1000', owner)), [])


class NewAccountTests(TestCase):
    def _owner(self, days):
        owner = make_user()
        type(owner).objects.filter(pk=owner.pk).update(created_at=timezone.now() - timedelta(days=days))
        owner.refresh_from_db()
        return owner

    def test_young_account(self):
        _configure(new_account_days=7)
        self.assertEqual(_hints(_ad(self._owner(2))), ['Новий акаунт: 2 дн.'])

    def test_old_account(self):
        _configure(new_account_days=7)
        self.assertEqual(_hints(_ad(self._owner(8))), [])

    def test_off_by_default(self):
        self.assertEqual(_hints(_ad(self._owner(0))), [])


class AdviceOnlyTests(TestCase):
    def test_hints_change_nothing(self):
        _configure(stop_words='toyota')
        listing = _ad()
        before = LocalListing.objects.filter(pk=listing.pk).values().get()
        _hints(listing)
        self.assertEqual(LocalListing.objects.filter(pk=listing.pk).values().get(), before)
