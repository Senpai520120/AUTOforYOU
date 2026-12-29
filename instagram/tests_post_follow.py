"""A published caption follows every field of the ad it shows; posts made before that are left alone."""
from importlib import import_module

from django.apps import apps

from instagram import content, service
from instagram.models import InstagramPost
from instagram.models import InstagramPostStatus as S
from instagram.signals import _TRACKED
from instagram.tests import InstagramTestCase
from tests.factories import make_region_city


class ReadFields:
    """Passes attributes of an ad through and remembers which were read."""

    def __init__(self, ad):
        self.ad, self.read = ad, set()

    def __getattr__(self, name):
        self.read.add('city_id' if name == 'city' else name)
        return getattr(self.ad, name)


class CaptionFollowsTheAdTests(InstagramTestCase):
    def changes(self):
        region, _ = make_region_city()
        return (('mileage_km', 99999), ('year', 2001), ('city', region.cities.create(name='Інше місто')))

    def save(self, listing, name, value):
        setattr(listing, name, value)
        with self.captureOnCommitCallbacks(execute=True):
            listing.save(update_fields=[name])

    def test_every_field_of_the_caption_is_tracked(self):
        ad = self.ad()
        ad.refresh_from_db()  # the price as the database gives it
        spy = ReadFields(ad)
        content.caption(spy)
        self.assertEqual(spy.read - {'pk'}, set(content.CAPTION_FIELDS))
        self.assertLessEqual(set(content.CAPTION_FIELDS), _TRACKED)

    def test_a_shown_field_removes_the_post(self):
        for name, value in self.changes():
            with self.subTest(name):
                post = self.posted()
                self.save(post.local_listing, name, value)
                post.refresh_from_db()
                self.assertIn(post.status, (S.DELETING, S.DELETED))
                InstagramPost.objects.all().delete()

    def test_a_shown_field_replaces_the_container(self):
        post = service.request_publish(self.ad())
        self.step(post)
        # as a bulk update does it: no signal, only the next step can notice
        type(post.local_listing).objects.filter(pk=post.local_listing_id).update(mileage_km=99999)
        self.step(post)
        self.assertEqual((post.status, post.container_id), (S.QUEUED, ''))
        self.assertNotIn('publish', self.graph.kinds())

    def test_a_post_made_before_is_not_republished(self):
        post = self.posted()
        fingerprint = post.fingerprint
        InstagramPost.objects.filter(pk=post.pk).update(details='')  # as the previous release left it
        service.reconcile()
        post.refresh_from_db()
        self.assertEqual((post.status, post.fingerprint), (S.POSTED, fingerprint))
        self.assertNotIn('delete', self.graph.kinds())

    def test_the_migration_lets_an_old_post_follow_the_ad(self):
        post = self.posted()
        fingerprint, listing = post.fingerprint, post.local_listing
        InstagramPost.objects.filter(pk=post.pk).update(details='')
        import_module('instagram.migrations.0003_instagrampost_details').fill_details(apps, None)
        service.reconcile()
        post.refresh_from_db()
        self.assertEqual((post.status, post.fingerprint), (S.POSTED, fingerprint))
        self.save(listing, 'mileage_km', 99999)
        post.refresh_from_db()
        self.assertIn(post.status, (S.DELETING, S.DELETED))
