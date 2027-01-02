"""The admin of masters: what a person applies as, decisions from the card, bookings."""
from datetime import timedelta
from unittest import mock

from django.db import DatabaseError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from metrics import dashboard
from tests.factories import make_moderator, make_pro, make_staff, make_user

from .models import Booking, BookingSlot, ProService, ProStatus, ServiceCategory, ServiceRequest

PROFILES = reverse('admin:services_proprofile_changelist')
BOOKINGS = reverse('admin:services_booking_changelist')
MASTERS_QUEUE = 'Анкети майстрів на модерації'


def card(profile) -> str:
    return reverse('admin:services_proprofile_change', args=[profile.pk])


def press(action, obj) -> dict:
    """The fields the button of the object page posts to the changelist."""
    return {'action': action, '_selected_action': obj.pk, 'index': 0, 'select_across': 0}


def applicant(**kw):
    """A profile in moderation whose master has confirmed the phone, so it may be published."""
    user = make_user(verified_phone=f'+38050{make_user().pk:07d}', phone_verified_at=timezone.now())
    return make_pro(user, status=ProStatus.MODERATION, submitted_at=timezone.now() - timedelta(days=2), **kw)


def add_speciality(profile, category, price=None):
    ProService.objects.create(profile=profile, category=category, price_from=price)


class MasterApplicationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.moderator = make_moderator()
        cls.first, cls.second = ServiceCategory.objects.order_by('order', 'name')[:2]
        cls.profile = applicant(category=cls.second.slug)
        add_speciality(cls.profile, cls.first)

    def setUp(self):
        self.client.force_login(self.moderator)

    def test_list_says_what_the_person_applies_as_and_how_long_they_wait(self):
        response = self.client.get(PROFILES)
        self.assertContains(response, f'{self.first.name}, {self.second.name}')
        self.assertContains(response, '2 дн. 0 год')

    def test_filter_and_search_by_speciality_show_the_master_once(self):
        other = applicant(category=ServiceCategory.objects.order_by('order', 'name')[2].slug)
        for query in (f'services__category__id__exact={self.first.pk}', f'q={self.first.name}'):
            with self.subTest(query):
                found = self.client.get(f'{PROFILES}?{query}').context['cl'].result_list
                self.assertEqual(list(found), [self.profile])
                self.assertNotIn(other, found)

    def test_list_and_card_say_that_the_phone_is_not_confirmed(self):
        for url in (PROFILES, card(self.profile)):
            with self.subTest(url):
                self.assertNotContains(self.client.get(url), 'Телефон не підтверджено')
        self.profile.user.phone_verified_at = None
        self.profile.user.save(update_fields=['phone_verified_at'])
        for url in (PROFILES, card(self.profile)):
            with self.subTest(url):
                self.assertContains(self.client.get(url), 'Телефон не підтверджено')

    def test_card_begins_with_the_role_and_the_prices(self):
        response = self.client.get(card(self.profile))
        self.assertEqual(response.context['adminform'].fieldsets[0][0], 'На яку роль подається')
        self.assertContains(response, f'{self.second.name} — ціна від 500.00 грн')
        self.assertContains(response, f'{self.first.name} — ціну не вказано')

    def test_buttons_fit_the_state_and_only_the_immediate_ones_ask_the_browser(self):
        response = self.client.get(card(self.profile))
        self.assertContains(response, f'action="{PROFILES}" class="afy-object-actions"')
        for name in ('publish', 'reject', 'block', 'mark_verified'):
            with self.subTest(name):
                self.assertContains(response, f'name="action" value="{name}"')
        self.assertNotContains(response, 'value="unblock"')
        self.assertNotContains(response, 'value="unmark_verified"')
        self.assertContains(response, 'data-confirm="Виконати дію «Опублікувати»?"')
        self.assertNotContains(response, 'data-confirm="Виконати дію «Відхилити')
        self.assertContains(response, 'core/admin_actions.js')

    def test_publish_from_the_card(self):
        self.client.get(card(self.profile))  # the version the moderator has seen
        self.client.post(PROFILES, press('publish', self.profile))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, ProStatus.PUBLISHED)

    def test_reject_from_the_card_asks_for_the_reason_first(self):
        page = self.client.post(PROFILES, press('reject', self.profile))
        self.assertTemplateUsed(page, 'admin/action_reason.html')
        self.client.post(PROFILES, {**press('reject', self.profile), 'apply': 1, 'reason': 'Немає фото робіт'})
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.status, self.profile.moderation_comment),
                         (ProStatus.REJECTED, 'Немає фото робіт'))

    def test_viewer_without_the_moderation_right_has_no_buttons(self):
        viewer = make_staff()
        viewer.user_permissions.add(*self.moderator.groups.get().permissions.filter(codename='view_proprofile'))
        self.client.force_login(viewer)
        response = self.client.get(card(self.profile))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'afy-object-actions')
        self.client.post(PROFILES, press('publish', self.profile))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, ProStatus.MODERATION)

    def test_anonymous_is_sent_to_the_login(self):
        self.client.logout()
        response = self.client.post(PROFILES, press('publish', self.profile))
        self.assertRedirects(response, f'{reverse("admin:login")}?next={PROFILES}', fetch_redirect_response=False)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, ProStatus.MODERATION)


class MastersQueueNoteTests(TestCase):
    def _note(self) -> str:
        return next(item['detail'] for item in dashboard.action_items() if item['label'] == MASTERS_QUEUE)

    def test_counts_waiting_masters_by_speciality_and_cuts_the_tail(self):
        categories = list(ServiceCategory.objects.order_by('order', 'name')[:7])
        applicant(category=categories[1].slug)
        applicant(category=categories[1].slug)
        busy = applicant(category=categories[0].slug)
        make_pro(category=categories[2].slug)  # published: nobody waits for it
        self.assertEqual(self._note(), f'{categories[1].name}: 2, {categories[0].name}: 1')
        for category in categories[2:]:
            add_speciality(busy, category)
        self.assertTrue(self._note().endswith(', ще 2'))

    def test_home_page_and_dashboard_show_the_note(self):
        profile = applicant()
        note = f'{profile.services.get().category.name}: 1'
        self.client.force_login(make_staff(superuser=True))
        for url in (reverse('admin:index'), reverse('owner_dashboard')):
            with self.subTest(url):
                self.assertContains(self.client.get(url), note)

    def test_failing_note_does_not_break_the_page(self):
        broken = mock.patch.object(ProService.objects, 'filter', side_effect=DatabaseError('boom'))
        with broken, self.assertLogs('metrics.dashboard', 'ERROR'):
            self.assertEqual(self._note(), '')


class BookingAndRequestAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.master = make_pro(display_name='Майстер Петро')
        cls.client_user = make_user()
        start = timezone.now() + timedelta(days=1)
        slot = BookingSlot.objects.create(master=cls.master, starts_at=start, ends_at=start + timedelta(hours=1))
        cls.booking = Booking.objects.create(slot=slot, client=cls.client_user)

    def test_moderator_reads_bookings_and_cannot_change_them(self):
        self.client.force_login(make_moderator())
        response = self.client.get(BOOKINGS)
        self.assertContains(response, 'Майстер Петро')
        change = reverse('admin:services_booking_change', args=[self.booking.pk])
        self.assertFalse(self.client.get(change).context['has_change_permission'])
        self.assertEqual(self.client.get(reverse('admin:services_booking_add')).status_code, 403)

    def test_staff_without_the_right_and_anonymous_are_refused(self):
        self.assertEqual(self.client.get(BOOKINGS).status_code, 302)
        self.client.force_login(make_staff())
        self.assertEqual(self.client.get(BOOKINGS).status_code, 403)

    def test_requests_are_found_by_master_name_and_author_id(self):
        request = ServiceRequest.objects.create(
            author=self.client_user, master=self.master, category=self.master.services.get().category,
            consent_at=timezone.now())
        self.client.force_login(make_staff(superuser=True))
        url = reverse('admin:services_servicerequest_changelist')
        for query in ('Петро', str(self.client_user.pk)):
            with self.subTest(query):
                self.assertEqual(list(self.client.get(url, {'q': query}).context['cl'].result_list), [request])
