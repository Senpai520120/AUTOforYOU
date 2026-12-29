"""A published channel post follows every field of the ad it shows."""
from unittest import mock

from telegram_bot import formatting
from telegram_bot.signals import _LOCAL_TRACKED
from telegram_bot.tests_channel_local import LocalChannelTestCase
from tests.factories import make_region_city


class ReadFields:
    """Passes attributes of an ad through and remembers which were read."""

    def __init__(self, ad):
        self.ad, self.read = ad, set()

    def __getattr__(self, name):
        self.read.add({'get_price_type_display': 'price_type', 'city': 'city_id'}.get(name, name))
        return getattr(self.ad, name)


class ChannelPostFollowsItsTextTests(LocalChannelTestCase):
    def test_every_field_of_the_card_is_tracked(self):
        spy = ReadFields(self.ad(status='active'))
        formatting.local_listing_card_html(spy, url='https://site.test/local/1')
        self.assertEqual(spy.read, set(_LOCAL_TRACKED) - {'status', 'has_contact_in_text'})

    def test_a_shown_field_edits_the_post(self):
        region, _ = make_region_city()
        other_city = region.cities.create(name='Інше місто')
        ad = self.ad(status='active')
        self.publish(ad)
        for name, value in (('mileage_km', 99999), ('year', 2001), ('price_type', 'negotiable'), ('city', other_city)):
            with self.subTest(name), mock.patch('telegram_bot.tasks.update_channel_post.delay') as update:
                self.assertNotEqual(getattr(ad, name), value)
                setattr(ad, name, value)
                with self.captureOnCommitCallbacks(execute=True):
                    ad.save(update_fields=[name])
                update.assert_called_once()

    def test_a_field_that_is_not_shown_leaves_the_post(self):
        ad = self.ad(status='active')
        self.publish(ad)
        ad.description = 'Новий опис'
        with mock.patch('telegram_bot.tasks.update_channel_post.delay') as update, \
                self.captureOnCommitCallbacks(execute=True):
            ad.save()
        update.assert_not_called()
