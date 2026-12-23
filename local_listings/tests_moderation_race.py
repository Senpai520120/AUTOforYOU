"""An ad changed after the moderator looked at it is not approved by the admin actions."""
import re
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from tests.factories import auth_client, make_local_listing, make_moderator, make_user
from tests.test_uploads import use_temp_media

from .admin import CARD_CHANGED, ListingCardForm, ModerationQueueAdmin
from .models import LocalListing
from .services import CHANGED_SINCE_SEEN, NOT_SEEN
from .tests_photo_order import add_photo, url

Status = LocalListing.Status
LIST = 'admin:local_listings_locallisting_changelist'
QUEUE = 'admin:local_listings_pendinglocallistingproxy_changelist'
CARD = 'admin:local_listings_pendinglocallistingproxy_change'
LIST_CARD = 'admin:local_listings_locallisting_change'


def posted_form(page) -> dict:
    """The data a browser would send back from an admin change page without touching anything."""
    forms = [page.context['adminform'].form]
    for inline in page.context['inline_admin_formsets']:
        forms += [inline.formset.management_form, *inline.formset.forms]
    data = {}
    for form in forms:
        for field in form:
            value = field.value()
            if value is not None and value is not False and not hasattr(value, 'url'):
                data[field.html_name] = value
    return data


class ModerationRaceTests(APITestCase):
    def setUp(self):
        use_temp_media(self)
        self.owner = make_user()
        self.listing = self.make_pending()
        self.client.force_login(make_moderator())

    def make_pending(self):
        listing = make_local_listing(self.owner, status=Status.PENDING)
        add_photo(listing, is_primary=True)
        add_photo(listing, position=1)
        return listing

    def open_list(self, name=QUEUE):
        """The hidden version fields of the list page, as the browser would post them back."""
        page = self.client.get(reverse(name)).content.decode()
        return re.findall(r'name="seen_version" value="([^"]+)"', page)

    def open_card(self):
        self.client.get(reverse(CARD, args=[self.listing.pk]))

    def approve(self, seen, *listings, name=QUEUE):
        response = self.client.post(reverse(name), {
            'action': 'approve_listings', 'seen_version': seen,
            '_selected_action': [listing.pk for listing in listings or [self.listing]],
        }, follow=True)
        return [str(message) for message in response.context['messages']]

    def status_of(self, listing):
        listing.refresh_from_db()
        return listing.status

    def change_text(self):
        self.listing.description = 'Інший текст'
        self.listing.save()

    def reorder_as_owner(self):
        ids = list(self.listing.images.order_by('position', 'pk').values_list('pk', flat=True))
        auth_client(self.owner).put(url(self.listing, 'order/'), {'ids': ids[::-1]}, format='json')

    def test_list_keeps_the_select_all_checkbox(self):
        self.assertContains(self.client.get(reverse(QUEUE)), 'id="action-toggle"', count=1)

    def test_unchanged_ad_is_approved_from_both_lists(self):
        for name in (QUEUE, LIST):
            with self.subTest(name=name):
                LocalListing.objects.filter(pk=self.listing.pk).update(status=Status.PENDING)
                self.approve(self.open_list(name), name=name)
                self.assertEqual(self.status_of(self.listing), Status.ACTIVE)

    def test_text_changed_after_the_list_was_opened(self):
        for name in (QUEUE, LIST):
            with self.subTest(name=name):
                seen = self.open_list(name)
                self.listing.description = f'Новий текст {name}'
                self.listing.save()
                messages = self.approve(seen, name=name)
                self.assertEqual(messages, [f'#{self.listing.pk}: {CHANGED_SINCE_SEEN}', 'Опубліковано оголошень: 0.'])
                self.assertEqual(self.status_of(self.listing), Status.PENDING)

    def test_photos_reordered_after_the_list_was_opened(self):
        seen = self.open_list()
        self.reorder_as_owner()
        self.approve(seen)
        self.assertEqual(self.status_of(self.listing), Status.PENDING)

    def test_photo_added_after_the_list_was_opened(self):
        seen = self.open_list()
        add_photo(self.listing, position=2)
        self.approve(seen)
        self.assertEqual(self.status_of(self.listing), Status.PENDING)

    def test_reloaded_list_does_not_replace_the_opened_card(self):
        self.open_card()
        self.change_text()
        self.approve(self.open_list())
        self.assertEqual(self.status_of(self.listing), Status.PENDING)

    def test_reopened_card_allows_the_approval(self):
        self.open_card()
        self.change_text()
        self.open_card()
        self.approve(self.open_list())
        self.assertEqual(self.status_of(self.listing), Status.ACTIVE)

    def test_bulk_approval_skips_only_the_changed_ad(self):
        other = self.make_pending()
        seen = self.open_list()
        self.change_text()
        messages = self.approve(seen, self.listing, other)
        self.assertEqual(messages, [f'#{self.listing.pk}: {CHANGED_SINCE_SEEN}', 'Опубліковано оголошень: 1.'])
        self.assertEqual(self.status_of(self.listing), Status.PENDING)
        self.assertEqual(self.status_of(other), Status.ACTIVE)

    def save_card(self, before_save=None, expected=302, **changes):
        """The moderator opens the card of the all-ads list, edits it and saves."""
        card = reverse(LIST_CARD, args=[self.listing.pk])
        data = {**posted_form(self.client.get(card)), **changes}
        if before_save:
            before_save()
        response = self.client.post(card, data)
        self.assertEqual(response.status_code, expected)
        return response

    def test_own_edit_of_the_moderator_does_not_block_the_approval(self):
        self.save_card(description='Виправлено модератором')
        self.approve(self.open_list())
        self.assertEqual(self.status_of(self.listing), Status.ACTIVE)
        self.assertEqual(self.listing.description, 'Виправлено модератором')

    def test_moderator_save_does_not_hide_a_parallel_edit_of_the_owner(self):
        def owner_changes_phone():  # a field the moderator form does not write back
            LocalListing.objects.filter(pk=self.listing.pk).update(contact_phone='+380671112233')

        self.save_card(before_save=owner_changes_phone, expected=200, description='Виправлено модератором')
        messages = self.approve(self.open_list())
        self.assertEqual(messages, [f'#{self.listing.pk}: {CHANGED_SINCE_SEEN}', 'Опубліковано оголошень: 0.'])
        self.assertEqual(self.status_of(self.listing), Status.PENDING)

    def test_stale_card_does_not_write_the_old_price_back(self):
        def owner_changes_price():
            self.listing.price = Decimal('777000')
            self.listing.save()

        response = self.save_card(before_save=owner_changes_price, expected=200, description='Виправлено')
        self.assertContains(response, CARD_CHANGED, count=1)
        self.listing.refresh_from_db()
        self.assertEqual((self.listing.price, self.listing.description == 'Виправлено'), (Decimal('777000'), False))

    def test_service_fields_do_not_make_the_card_stale(self):
        def site_writes():
            LocalListing.objects.filter(pk=self.listing.pk).update(
                autohide_deferred_at=timezone.now(), expiry_warned=True, updated_at=timezone.now())

        self.save_card(before_save=site_writes, description='Виправлено')
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.description, 'Виправлено')
        self.assertTrue(self.listing.expiry_warned)
        self.assertIsNotNone(self.listing.autohide_deferred_at)

    def test_save_keeps_a_service_field_written_after_the_card_was_loaded(self):
        clean = ListingCardForm.clean

        def site_writes_first(form):
            LocalListing.objects.filter(pk=self.listing.pk).update(autohide_deferred_at=timezone.now())
            return clean(form)

        with patch.object(ListingCardForm, 'clean', site_writes_first):
            self.save_card(description='Виправлено')
        self.listing.refresh_from_db()
        self.assertIsNotNone(self.listing.autohide_deferred_at)

    def test_refusal_offers_a_link_to_open_the_card_again(self):
        response = self.save_card(expected=200, seen_state='', description='Виправлено')
        self.assertContains(response, '<a href="">Відкрийте картку ще раз</a>', count=1)

    def test_both_cards_send_the_state_field(self):
        for name in ('admin:local_listings_pendinglocallistingproxy_change', LIST_CARD):
            with self.subTest(name=name):
                page = self.client.get(reverse(name, args=[self.listing.pk]))
                self.assertContains(page, 'type="hidden" name="seen_state"', count=1)

    def test_card_without_the_state_field_is_refused(self):
        response = self.save_card(expected=200, seen_state='', description='Виправлено')
        self.assertContains(response, CARD_CHANGED, count=1)

    def test_status_change_makes_the_card_stale(self):
        def payment_applied():
            LocalListing.objects.filter(pk=self.listing.pk).update(
                promoted_until=timezone.now() + timedelta(days=1))

        self.save_card(before_save=payment_applied, expected=200)

    def test_card_is_locked_before_the_comparison(self):
        card = reverse(LIST_CARD, args=[self.listing.pk])
        data = posted_form(self.client.get(card))
        manager = LocalListing.objects
        with patch.object(manager, 'select_for_update', wraps=manager.select_for_update) as lock:
            self.client.post(card, data)
        self.assertGreaterEqual(lock.call_count, 2)  # the form and the «seen card» check of save_model

    def test_missing_version_field_refuses_the_approval(self):
        messages = self.approve([])
        self.assertEqual(messages, [f'{NOT_SEEN} Пропущено: 1.', 'Опубліковано оголошень: 0.'])
        self.assertEqual(self.status_of(self.listing), Status.PENDING)

    def test_select_across_approves_only_the_ads_that_were_shown(self):
        third, other = self.make_pending(), self.make_pending()
        with patch.object(ModerationQueueAdmin, 'list_per_page', 1):
            seen = self.open_list()  # the first page holds the longest waiting ad only
            response = self.client.post(reverse(QUEUE), {
                'action': 'approve_listings', 'seen_version': seen, 'select_across': '1',
                '_selected_action': [self.listing.pk],
            }, follow=True)
        self.assertEqual([str(message) for message in response.context['messages']],
                         [f'{NOT_SEEN} Пропущено: 2.', 'Опубліковано оголошень: 1.'])
        self.assertEqual(self.status_of(self.listing), Status.ACTIVE)
        self.assertEqual(self.status_of(third), Status.PENDING)
        self.assertEqual(self.status_of(other), Status.PENDING)
