"""Buttons of the object page, and the compact home page and changelists."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from local_listings.models import BlockedSource, DealerPage, DealerPageStatus, LocalListing
from reports.models import Report
from tests.factories import make_local_listing, make_photo, make_staff, make_user
from users.models import DealerApplication

BUTTON = 'name="action" value="{}"'


def change_url(obj) -> str:
    return reverse(f'admin:{obj._meta.app_label}_{obj._meta.model_name}_change', args=[obj.pk])


def list_url(model) -> str:
    return reverse(f'admin:{model._meta.app_label}_{model._meta.model_name}_changelist')


class ObjectActionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_staff(superuser=True)

    def setUp(self):
        self.client.force_login(self.owner)

    def assertButtons(self, obj, shown, hidden):
        response = self.client.get(change_url(obj))
        for name in shown:
            with self.subTest(shown=name):
                self.assertContains(response, BUTTON.format(name))
        for name in hidden:
            with self.subTest(hidden=name):
                self.assertNotContains(response, BUTTON.format(name))

    def test_user_who_is_not_blocked(self):
        self.assertButtons(make_user(), ['ban_users', 'assign_broker', 'anonymize'],
                           ['unban_users', 'change_ban_term', 'remove_photos', 'delete_selected'])

    def test_no_role_is_offered_on_ones_own_card_or_a_superuser(self):
        for obj in (self.owner, make_staff(superuser=True)):
            self.assertButtons(obj, [], ['assign_broker', 'assign_moderator', 'assign_partner'])

    def test_blocked_user(self):
        self.assertButtons(make_user(is_banned=True), ['unban_users', 'change_ban_term'], ['ban_users'])

    def test_dealer_application_is_decided_once(self):
        application = DealerApplication.objects.create(
            user=make_user(), company_name='Авто', full_name='Іван', contact_phone='+380501234567',
            agreed_to_processing_at=timezone.now())
        self.assertButtons(application, ['_approve', '_reject'], [])
        application.status = DealerApplication.Status.APPROVED
        application.save(update_fields=['status'])
        self.assertButtons(application, [], ['_approve', '_reject'])

    def test_dealer_page(self):
        page = DealerPage.objects.create(user=make_user(), name='Салон', status=DealerPageStatus.MODERATION)
        self.assertButtons(page, ['publish_dealer_pages', 'reject_dealer_pages', 'block_dealer_pages'],
                           ['unblock_dealer_pages'])

    def test_report_offers_only_what_fits_its_target(self):
        on_listing = Report.objects.create(
            reporter=make_user(), listing=make_local_listing(make_user()), reason='fraud')
        self.assertButtons(on_listing, ['hide_listing', 'ban_reported_user', 'dismiss_report'],
                           ['warn_reported_user', 'hide_pro_review', 'hide_reported_open_request'])
        on_user = Report.objects.create(reporter=make_user(), reported_user=make_user(), reason='insult')
        self.assertButtons(on_user, ['warn_reported_user', 'ban_reported_user'],
                           ['hide_listing', 'remove_reported_photo'])

    def test_blocked_listing(self):
        listing = make_local_listing(make_user(), status=LocalListing.Status.BLOCKED,
                                     blocked_source=BlockedSource.MODERATOR)
        self.assertButtons(listing, ['unblock'], ['approve_listings', 'reject_with_reason', 'publish_to_telegram'])

    def test_approve_from_the_card_of_the_queue(self):
        listing = make_local_listing(make_user(), status=LocalListing.Status.PENDING)
        for seed in range(1, 6):
            listing.images.create(image=make_photo(seed=seed))
        queue = reverse('admin:local_listings_pendinglocallistingproxy_change', args=[listing.pk])
        self.assertContains(self.client.get(queue), BUTTON.format('approve_listings'))
        self.client.post(reverse('admin:local_listings_pendinglocallistingproxy_changelist'), {
            'action': 'approve_listings', '_selected_action': listing.pk, 'index': 0, 'select_across': 0})
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.ACTIVE)

    def test_no_buttons_on_add_and_popup_pages(self):
        for url in (reverse('admin:users_customuser_add'), f'{change_url(make_user())}?_popup=1'):
            with self.subTest(url):
                self.assertNotContains(self.client.get(url), 'afy-object-actions')

    def test_staff_who_may_not_edit_the_account_has_no_buttons(self):
        editor = make_staff()
        editor.user_permissions.add(*Permission.objects.filter(
            codename__in=['view_customuser', 'change_customuser']))
        self.client.force_login(editor)
        self.assertContains(self.client.get(change_url(make_user())), 'afy-object-actions')
        # Another staff member's account is edited only by a superuser.
        colleague = make_staff(phone_verified_at=timezone.now())  # has something to reset
        self.assertNotContains(self.client.get(change_url(colleague)), 'afy-object-actions')


class CompactPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_staff(superuser=True)

    def setUp(self):
        self.client.force_login(self.owner)

    def test_home_has_one_line_per_section_with_an_add_link(self):
        response = self.client.get(reverse('admin:index'))
        self.assertContains(response, '<div class="afy-groups">')
        self.assertContains(response, f'href="{reverse("admin:users_customuser_add")}" class="afy-add" aria-label=')
        self.assertNotContains(response, 'class="changelink"')

    def test_only_the_first_filters_and_the_active_ones_are_unfolded(self):
        url = list_url(LocalListing)
        self.assertEqual(self._open_filters(url), 2)
        self.assertEqual(self._open_filters(f'{url}?body_type__exact=sedan'), 3)

    def _open_filters(self, url) -> int:
        lines = self.client.get(url).content.decode().splitlines()
        return sum(line.startswith('<details data-filter-title=') and line.endswith(' open>') for line in lines)

    def test_the_actions_button_is_in_ukrainian(self):
        response = self.client.get(list_url(LocalListing))
        self.assertContains(response, 'name="index" value="0">Виконати</button>')
        self.assertNotContains(response, '>Run</button>')


class ResetPhoneVerificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.people = {
            name: make_user(verified_phone=f'+38050000000{n}', phone_verified_at=timezone.now(), **extra)
            for n, (name, extra) in enumerate((
                ('plain', {}), ('staff', {'is_staff': True}), ('superuser', {'is_superuser': True})), start=1)
        }

    def reset(self, operator):
        self.client.force_login(operator)
        response = self.client.post(list_url(get_user_model()), {
            'action': 'reset_phone_verification', '_selected_action': [u.pk for u in self.people.values()],
        })
        self.assertEqual(response.status_code, 302)
        for user in self.people.values():
            user.refresh_from_db()

    def test_staff_keeps_the_phone_of_staff_and_superusers(self):
        operator = make_staff()
        operator.user_permissions.add(*Permission.objects.filter(
            codename__in=['view_customuser', 'change_customuser']))
        self.reset(operator)
        self.assertIsNone(self.people['plain'].verified_phone)
        self.assertEqual(self.people['staff'].verified_phone, '+380500000002')
        self.assertEqual(self.people['superuser'].verified_phone, '+380500000003')
        logged = AuditLog.objects.filter(action=AuditAction.USER_PHONE_RESET).values_list('target_id', flat=True)
        self.assertEqual(list(logged), [str(self.people['plain'].pk)])

    def test_superuser_resets_everyone(self):
        self.reset(make_staff(superuser=True))
        self.assertEqual([u.verified_phone for u in self.people.values()], [None, None, None])
