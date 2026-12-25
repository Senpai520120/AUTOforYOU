"""Ad pages /l/<slug> (task 9.30): admin rules, public API, lead source."""
from django.contrib.admin.sites import site
from django.core.exceptions import ValidationError
from django.test import RequestFactory
from rest_framework.test import APIClient

from content.models import DRAFT_MARKER, DRAFT_MARKER_ERROR, RATE_MARKER_ERROR
from landings.models import UNPUBLISHED_MODEL_PAGE_ERROR, AdLandingPage
from landings.tests import LIST_URL, SeededCase, make_page
from leads.models import Lead
from site_settings.models import SiteSettings
from tests.factories import make_admin_role, make_moderator

BENEFITS = 'Перша перевага\n\n Друга перевага \nТретя перевага'


def make_ad(slug='spring', **kw):
    fields = {'title': 'Заголовок', 'subtitle': 'Підзаголовок', 'benefits': BENEFITS, 'is_published': True}
    return AdLandingPage.objects.create(slug=slug, **{**fields, **kw})


def ad_url(slug):
    return f'{LIST_URL}ad/{slug}/'


class AdPageRulesTests(SeededCase):
    def assert_rejected(self, field, message, **kw):
        page = AdLandingPage(**{'slug': 'a', 'title': 'Т', 'benefits': BENEFITS, 'is_published': True, **kw})
        with self.assertRaises(ValidationError) as ctx:
            page.full_clean()
        self.assertEqual(ctx.exception.message_dict, {field: [message]})

    def test_publication_needs_three_to_six_benefits(self):
        for count in (2, 7):
            with self.subTest(count=count):
                self.assert_rejected(
                    'is_published', f'Для публікації потрібно від 3 до 6 переваг, зараз {count}.',
                    benefits='\n'.join(['п'] * count))
        for count in (3, 6):
            with self.subTest(count=count):
                AdLandingPage(slug='a', title='Т', benefits='\n'.join(['п'] * count), is_published=True).full_clean()

    def test_publication_rejects_draft_marker_in_any_text(self):
        marked = f'[{DRAFT_MARKER} З БРОКЕРОМ]'
        for field, value in (('title', marked), ('subtitle', marked), ('benefits', f'а\nб\n{marked}')):
            with self.subTest(field=field):
                self.assert_rejected('is_published', DRAFT_MARKER_ERROR, **{field: value})

    def test_publication_rejects_prices_in_texts(self):
        self.assert_rejected('is_published', RATE_MARKER_ERROR, subtitle='Від 5000 $')

    def test_draft_is_saved_unfinished(self):
        AdLandingPage(slug='a', title=DRAFT_MARKER).full_clean()

    def test_unpublished_model_page_cannot_be_linked(self):
        self.assert_rejected('model_page', UNPUBLISHED_MODEL_PAGE_ERROR, model_page=make_page())

    def test_admin_only_for_admin_role(self):
        model_admin = site._registry[AdLandingPage]
        request = RequestFactory().get('/admin/')
        request.user = make_admin_role()
        self.assertTrue(model_admin.has_add_permission(request))
        request.user = make_moderator()
        self.assertFalse(model_admin.has_view_permission(request))


class AdPageApiTests(SeededCase):
    def test_published_page_without_model_has_no_price(self):
        make_ad()
        response = APIClient().get(ad_url('spring'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {
            'slug': 'spring', 'title': 'Заголовок', 'subtitle': 'Підзаголовок',
            'benefits': ['Перша перевага', 'Друга перевага', 'Третя перевага']})

    def test_price_is_the_calculation_of_the_linked_model_page(self):
        make_ad(model_page=make_page(is_published=True))
        calc = APIClient().get(f'{LIST_URL}toyota-camry/').data['calculation']
        price = APIClient().get(ad_url('spring')).data['price']
        self.assertEqual(
            (price['total_usd'], price['total_uah'], price['is_estimate'], price['vehicle'], price['year']),
            (calc['total_usd_full'], calc['total_uah'], True, 'Toyota Camry', 2018))

    def test_no_price_when_model_page_is_unpublished_later(self):
        model_page = make_page(is_published=True)
        make_ad(model_page=model_page)
        model_page.is_published = False
        model_page.save()
        response = APIClient().get(ad_url('spring'))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('price', response.data)

    def test_no_price_without_active_rates(self):
        make_ad(model_page=make_page(is_published=True))
        self.expire_rates()
        self.assertNotIn('price', APIClient().get(ad_url('spring')).data)

    def test_draft_unknown_and_marked_pages_are_404(self):
        make_ad('draft', is_published=False)
        make_ad('marked', title=DRAFT_MARKER)  # saved past full_clean
        for slug in ('draft', 'marked', 'unknown'):
            with self.subTest(slug=slug):
                self.assertEqual(APIClient().get(ad_url(slug)).status_code, 404)

    def test_read_only(self):
        make_ad()
        self.assertEqual(APIClient().delete(ad_url('spring')).status_code, 405)


class AdPageLeadTests(SeededCase):
    def test_lead_keeps_source_page_and_utm(self):
        settings = SiteSettings.load()
        settings.partner_name = 'Партнер'
        settings.save()
        response = APIClient().post('/api/v1/leads/', {
            'name': 'Тест', 'phone': '0671234567', 'source': 'ad_landing', 'consent': True,
            'partner_consent': True, 'page_url': '/l/spring', 'utm': {'source': 'meta', 'campaign': 'spring'},
        }, format='json')
        self.assertEqual(response.status_code, 201)
        lead = Lead.objects.get()
        self.assertEqual(
            (lead.source, lead.page_url, lead.utm, lead.total_usd, lead.get_source_display()),
            ('ad_landing', '/l/spring', {'source': 'meta', 'campaign': 'spring'}, None, 'Рекламна сторінка'))
