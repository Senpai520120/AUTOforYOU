"""The user card: links to what the account has, and the filters behind them."""
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from deals.models import Deal
from reports.models import Report
from services.models import ServiceRequest
from tests.factories import make_lead, make_local_listing, make_pro, make_staff, make_user

from .models import DealerApplication

USERS = reverse('admin:users_customuser_changelist')


def card(user) -> str:
    return reverse('admin:users_customuser_change', args=[user.pk])


def link(model_url_name, query, user) -> str:
    return f'{reverse(f"admin:{model_url_name}_changelist")}?{query}={user.pk}'


LINKS = (
    ('local_listings_locallisting', 'owner__id__exact', 1),
    ('users_dealerapplication', 'user__id__exact', 1),
    ('leads_lead', 'user__id__exact', 1),
    ('reports_report', 'against', 2),
    ('reports_report', 'reporter__id__exact', 1),
    ('services_servicerequest', 'author__id__exact', 1),
    ('deals_deal', 'person', 2),
)


class UserHoldingsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.person = make_user()
        cls.master = make_pro(cls.person, status='moderation')
        listing = make_local_listing(cls.person)
        stranger_listing = make_local_listing(make_user())
        DealerApplication.objects.create(
            user=cls.person, company_name='Авто', full_name='Іван', contact_phone='+380501234567',
            agreed_to_processing_at=timezone.now())
        make_lead(public_id='AFY-H-1', user=cls.person)
        make_lead(public_id='AFY-H-2')
        Report.objects.create(reporter=make_user(), reported_user=cls.person, reason='insult')
        Report.objects.create(reporter=make_user(), listing=listing, reason='fraud')
        Report.objects.create(reporter=cls.person, listing=stranger_listing, reason='spam')
        other_master = make_pro()
        ServiceRequest.objects.create(
            author=cls.person, master=other_master, category=other_master.services.get().category,
            consent_at=timezone.now())
        Deal.objects.create(listing=listing, seller=cls.person, buyer=make_user())
        Deal.objects.create(listing=stranger_listing, seller=stranger_listing.owner, buyer=cls.person)
        Deal.objects.create(listing=stranger_listing, seller=stranger_listing.owner, buyer=make_user())

    def test_every_link_opens_the_rows_of_this_account_only(self):
        self.client.force_login(make_staff(superuser=True))
        response = self.client.get(card(self.person))
        for model, query, count in LINKS:
            url = link(model, query, self.person)
            with self.subTest(url):
                self.assertContains(response, f'<a href="{url}">{count}</a>')
                self.assertEqual(self.client.get(url).context['cl'].result_count, count)

    def test_master_profile_is_named_with_its_speciality_and_state(self):
        self.client.force_login(make_staff(superuser=True))
        category = self.master.services.get().category.name
        url = reverse('admin:services_proprofile_change', args=[self.master.pk])
        self.assertContains(self.client.get(card(self.person)),
                            f'<a href="{url}">{category}</a> — На модерації')

    def test_only_lists_the_staff_member_may_view(self):
        viewer = make_staff()
        viewer.user_permissions.add(*Permission.objects.filter(
            codename__in=['view_customuser', 'view_locallisting']))
        self.client.force_login(viewer)
        response = self.client.get(card(self.person))
        self.assertContains(response, link('local_listings_locallisting', 'owner__id__exact', self.person))
        for model, query, _ in LINKS[1:]:
            with self.subTest(model):
                self.assertNotContains(response, link(model, query, self.person))
        self.assertNotContains(response, 'Анкета майстра')

    def test_anonymous_and_staff_without_rights_do_not_open_the_card(self):
        self.assertEqual(self.client.get(card(self.person)).status_code, 302)
        self.client.force_login(make_staff())
        self.assertEqual(self.client.get(card(self.person)).status_code, 403)

    def test_list_filters_masters(self):
        published = make_pro().user
        self.client.force_login(make_staff(superuser=True))
        found = {
            value: set(self.client.get(USERS, {'master': value}).context['cl'].result_list)
            for value in ('moderation', 'published', 'any')
        }
        self.assertEqual(found['moderation'], {self.person})
        self.assertIn(published, found['published'])
        self.assertNotIn(self.person, found['published'])
        self.assertTrue(found['any'] >= found['published'] | found['moderation'])

    def test_master_filter_needs_the_right_to_view_profiles(self):
        viewer = make_staff()
        viewer.user_permissions.add(*Permission.objects.filter(codename='view_customuser'))
        self.client.force_login(viewer)
        response = self.client.get(USERS, {'master': 'moderation'})
        self.assertIn(viewer, response.context['cl'].result_list)
        self.assertNotContains(response, 'Анкета на модерації')

    def test_person_filter_shows_nothing_for_a_number_that_is_not_an_id(self):
        self.client.force_login(make_staff(superuser=True))
        for url, parameter in ((reverse('admin:deals_deal_changelist'), 'person'),
                               (reverse('admin:reports_report_changelist'), 'against')):
            for value in ('99999999999999999999', 'abc', '-1'):
                with self.subTest(parameter=parameter, value=value):
                    response = self.client.get(url, {parameter: value})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.context['cl'].result_count, 0)
