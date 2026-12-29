import io
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from tests.base import CleanCacheTestCase
from tests.factories import make_admin_role, make_moderator, make_staff, make_user

from .models import (
    CONSENT_REQUIRED_ERROR,
    DRAFT_MARKER_ERROR,
    RATE_MARKER_ERROR,
    Article,
    ArticleSlug,
    BlogPost,
    FaqItem,
    ImportCase,
    ImportStep,
    ServicePrice,
)

HOW = '/api/v1/content/how-it-works/'
FAQ = '/api/v1/content/faq/'
CUSTOMS = '/api/v1/content/articles/customs/'
PRICES = '/api/v1/content/prices/'
CASES = '/api/v1/content/cases/'
BLOG = '/api/v1/content/blog/'


class DraftMigrationTests(TestCase):
    def test_drafts_created_inactive_with_marker(self):
        self.assertGreaterEqual(ImportStep.objects.count(), 6)
        self.assertGreaterEqual(FaqItem.objects.count(), 6)
        self.assertFalse(ImportStep.objects.filter(is_active=True).exists())
        self.assertFalse(FaqItem.objects.filter(is_active=True).exists())
        self.assertTrue(ImportStep.objects.filter(duration__contains='[ПЕРЕВІРИТИ').exists())


class SaleRuleDraftTests(TestCase):
    def test_183_days_slot_cannot_be_published_as_is(self):
        item = FaqItem.objects.get(answer__contains='183')
        self.assertFalse(item.is_active)
        item.is_active = True
        with self.assertRaisesMessage(ValidationError, DRAFT_MARKER_ERROR):
            item.full_clean()


class HowItWorksApiTests(CleanCacheTestCase):
    def test_drafts_only_means_not_published(self):
        r = APIClient().get(HOW)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'published': False, 'steps': [], 'faq': []})

    def test_active_only_in_order_without_service_fields(self):
        ImportStep.objects.all().delete()
        FaqItem.objects.all().delete()
        ImportStep.objects.create(title='Б', order=2, is_active=True)
        ImportStep.objects.create(title='А', order=1, is_active=True, duration='2 тижні')
        ImportStep.objects.create(title='Прихований', order=0, is_active=False)
        FaqItem.objects.create(question='Q2', answer='A2', order=2, is_active=True)
        FaqItem.objects.create(question='Q1', answer='A1', order=1, is_active=True)
        FaqItem.objects.create(question='Q0', answer='A0', order=0, is_active=False)
        data = APIClient().get(HOW).json()
        self.assertTrue(data['published'])
        self.assertEqual([s['title'] for s in data['steps']], ['А', 'Б'])
        self.assertEqual([f['question'] for f in data['faq']], ['Q1', 'Q2'])
        self.assertEqual(set(data['steps'][0]), {'title', 'description', 'duration'})
        self.assertEqual(set(data['faq'][0]), {'question', 'answer'})


class MarkerLeakTests(CleanCacheTestCase):
    """A record enabled bypassing clean() (update/save) with the marker does not get into the API."""

    def test_activated_via_update_does_not_leak(self):
        ImportStep.objects.update(is_active=True)
        FaqItem.objects.update(is_active=True, show_on_calculator=True)
        self.assertEqual(APIClient().get(HOW).json(), {'published': False, 'steps': [], 'faq': []})
        self.assertEqual(APIClient().get(FAQ, {'place': 'calculator'}).json(), {'faq': []})

    def test_clean_record_still_published_next_to_marked_one(self):
        ImportStep.objects.update(is_active=True)
        ImportStep.objects.create(title='Чистий', order=0, is_active=True)
        data = APIClient().get(HOW).json()
        self.assertEqual([s['title'] for s in data['steps']], ['Чистий'])


class FaqPlaceTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        FaqItem.objects.all().delete()
        FaqItem.objects.create(question='Є', answer='a', is_active=True, show_on_calculator=True)
        FaqItem.objects.create(question='Немає', answer='a', is_active=True, show_on_calculator=False)
        FaqItem.objects.create(question='Чернетка', answer='a', is_active=False, show_on_calculator=True)

    def test_calculator_place_filters_by_flag(self):
        r = APIClient().get(FAQ, {'place': 'calculator'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([f['question'] for f in r.json()['faq']], ['Є'])

    def test_unknown_place_gives_empty_list(self):
        r = APIClient().get(FAQ, {'place': 'zzz'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'faq': []})

    def test_missing_place_gives_empty_list(self):
        r = APIClient().get(FAQ)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'faq': []})


class AdminTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(make_staff(superuser=True))

    def _post_step(self, obj, **over):
        data = {'title': obj.title, 'description': obj.description, 'duration': obj.duration,
                'order': obj.order, 'is_active': 'on'}
        data.update(over)
        return self.client.post(reverse('admin:content_importstep_change', args=[obj.pk]), data)

    def test_cannot_activate_with_marker(self):
        step = ImportStep.objects.first()
        r = self._post_step(step)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, DRAFT_MARKER_ERROR)
        step.refresh_from_db()
        self.assertFalse(step.is_active)

    def test_activate_after_marker_removed_updates_api(self):
        self.assertFalse(APIClient().get(HOW).json()['published'])  # cache warm-up
        step = ImportStep.objects.first()
        r = self._post_step(step, duration='2 тижні', description='Опис без позначки')
        self.assertEqual(r.status_code, 302)
        data = APIClient().get(HOW).json()
        self.assertTrue(data['published'])
        self.assertEqual(data['steps'][0]['duration'], '2 тижні')

    def test_marker_check_is_case_insensitive_for_faq(self):
        item = FaqItem.objects.first()
        item.is_active = True
        item.answer = 'текст [перевірити з брокером]'
        with self.assertRaisesMessage(ValidationError, DRAFT_MARKER_ERROR):
            item.full_clean()

    def test_inactive_draft_with_marker_is_valid(self):
        FaqItem.objects.first().full_clean()

    def test_delete_clears_cache(self):
        ImportStep.objects.all().delete()
        ImportStep.objects.create(title='Чистий', is_active=True)
        cache.clear()
        self.assertTrue(APIClient().get(HOW).json()['published'])
        ImportStep.objects.all().delete()
        self.assertFalse(APIClient().get(HOW).json()['published'])

    def test_admin_role_allowed(self):
        self.client.force_login(make_admin_role())
        r = self.client.get(reverse('admin:content_importstep_changelist'))
        self.assertEqual(r.status_code, 200)

    def test_moderator_has_no_access(self):
        self.client.force_login(make_moderator())
        self.assertEqual(self.client.get(reverse('admin:content_importstep_changelist')).status_code, 403)
        self.assertEqual(self.client.get(reverse('admin:content_faqitem_changelist')).status_code, 403)

    def test_buyer_has_no_access(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(reverse('admin:content_importstep_changelist')).status_code, 302)

    def test_anonymous_redirected_to_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('admin:content_importstep_changelist')).status_code, 302)

    def test_staff_with_model_permissions_but_no_admin_role_is_denied(self):
        user = make_staff()  # is_staff, role=buyer, not superuser
        user.user_permissions.set(Permission.objects.filter(content_type__app_label='content'))
        self.client.force_login(user)
        for name in ('content_importstep_changelist', 'content_faqitem_changelist'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f'admin:{name}')).status_code, 403)

    def test_list_editable_cannot_activate_record_with_marker(self):
        item = FaqItem.objects.first()
        r = self.client.post(reverse('admin:content_faqitem_changelist'), {
            'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '1', 'form-MIN_NUM_FORMS': '0', 'form-MAX_NUM_FORMS': '1000',
            'form-0-id': item.pk, 'form-0-order': item.order, 'form-0-is_active': 'on',
            'form-0-show_on_calculator': '', '_save': 'Save',
        })
        self.assertEqual(r.status_code, 200)
        item.refresh_from_db()
        self.assertFalse(item.is_active)


class ArticleApiTests(CleanCacheTestCase):
    def make(self, **kw):
        return Article.objects.create(**{'slug': ArticleSlug.CUSTOMS, 'title': 'Заголовок', 'body': 'Текст', **kw})

    def test_published_article_without_service_fields(self):
        self.make(is_published=True)
        r = APIClient().get(CUSTOMS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.json()), {'title', 'body', 'updated_at'})

    def test_unpublished_is_404(self):
        self.make()
        self.assertEqual(APIClient().get(CUSTOMS).status_code, 404)

    def test_unknown_slug_is_404(self):
        self.assertEqual(APIClient().get('/api/v1/content/articles/nope/').status_code, 404)

    def test_draft_marker_published_by_bypass_is_404(self):
        self.make(is_published=True, body='[ПЕРЕВІРИТИ З БРОКЕРОМ]')
        self.assertEqual(APIClient().get(CUSTOMS).status_code, 404)

    def test_saving_drops_the_cached_answer(self):
        article = self.make()
        self.assertEqual(APIClient().get(CUSTOMS).status_code, 404)
        article.is_published = True
        article.save()
        self.assertEqual(APIClient().get(CUSTOMS).status_code, 200)

    def test_publication_rejects_rate_figures(self):
        for body in ('Мито 10%', 'Акциз €50', 'Збір $100'):
            with self.subTest(body=body):
                with self.assertRaisesMessage(ValidationError, RATE_MARKER_ERROR):
                    Article(slug=ArticleSlug.CUSTOMS, title='T', body=body, is_published=True).full_clean()

    def test_publication_rejects_draft_marker(self):
        with self.assertRaisesMessage(ValidationError, DRAFT_MARKER_ERROR):
            Article(slug=ArticleSlug.CUSTOMS, title='T', body='перевірити', is_published=True).full_clean()

    def test_draft_may_hold_anything(self):
        Article(slug=ArticleSlug.CUSTOMS, title='T', body='10% [ПЕРЕВІРИТИ]').full_clean()

    def test_admin_is_closed_for_moderator(self):
        client = self.client
        client.force_login(make_moderator())
        self.assertEqual(client.get('/admin/content/article/').status_code, 403)


class PriceListApiTests(CleanCacheTestCase):
    def make(self, **kw):
        return ServicePrice.objects.create(**{
            'service': 'Підбір', 'price': Decimal('150.50'), 'currency': 'USD', 'payment_stage': 'До торгів',
            'is_active': True, **kw})

    def rows(self):
        r = APIClient().get(PRICES)
        self.assertEqual(r.status_code, 200)
        return r.json()['results']

    def test_empty_without_rows(self):
        self.assertEqual(self.rows(), [])

    def test_only_active_rows_without_draft_marker_in_admin_order(self):
        self.make(service='Друга', order=2)
        self.make(service='Перша', order=1, refund_condition='Повертаємо')
        self.make(service='Вимкнена', is_active=False)
        self.make(service='Чернетка', refund_condition='перевірити')
        self.assertEqual(self.rows(), [
            {'service': 'Перша', 'price': '150.50', 'currency': 'USD', 'payment_stage': 'До торгів',
             'refund_condition': 'Повертаємо'},
            {'service': 'Друга', 'price': '150.50', 'currency': 'USD', 'payment_stage': 'До торгів',
             'refund_condition': ''},
        ])

    def test_saving_drops_the_cached_answer(self):
        self.assertEqual(self.rows(), [])
        self.make()
        self.assertEqual(len(self.rows()), 1)

    def test_negative_price_is_rejected(self):
        with self.assertRaisesMessage(ValidationError, 'price'):
            ServicePrice(service='S', price=Decimal('-1'), currency='USD', payment_stage='P').full_clean()

    def test_admin_is_closed_for_moderator(self):
        self.client.force_login(make_moderator())
        self.assertEqual(self.client.get('/admin/content/serviceprice/').status_code, 403)


def case_fields(**kw):
    return {'title': 'Toyota Camry 2019', 'planned_usd': Decimal('10000'), 'actual_usd': Decimal('10350.50'),
            'consent_date': timezone.localdate(), 'consent_reference': 'Договір 1', 'is_active': True, **kw}


class ImportCaseTests(CleanCacheTestCase):
    def rows(self):
        r = APIClient().get(CASES)
        self.assertEqual(r.status_code, 200)
        return r.json()['results']

    def test_published_case_has_computed_difference_and_no_consent_fields(self):
        ImportCase.objects.create(**case_fields(comment='Дорожчий фрахт'))
        self.assertEqual(self.rows(), [{
            'title': 'Toyota Camry 2019', 'comment': 'Дорожчий фрахт', 'planned_usd': '10000.00',
            'actual_usd': '10350.50', 'difference_usd': '350.50'}])

    def test_cheaper_than_planned_is_negative(self):
        self.assertEqual(ImportCase(**case_fields(actual_usd=Decimal('9900'))).difference_usd, Decimal('-100'))

    def test_hidden_when_inactive_or_bypassed_with_personal_data(self):
        ImportCase.objects.create(**case_fields(is_active=False))
        ImportCase.objects.create(**case_fields(comment='тел. 067 123 45 67'))
        self.assertEqual(self.rows(), [])

    def test_publication_requires_both_consent_fields(self):
        for missing in ({'consent_date': None}, {'consent_reference': ''}):
            with self.subTest(missing=missing):
                with self.assertRaisesMessage(ValidationError, CONSENT_REQUIRED_ERROR):
                    ImportCase(**case_fields(**missing)).full_clean()
                with transaction.atomic(), self.assertRaises(IntegrityError):
                    ImportCase.objects.create(**case_fields(**missing))

    def test_draft_needs_no_consent(self):
        ImportCase(**case_fields(is_active=False, consent_date=None, consent_reference='')).full_clean()

    def test_future_consent_date_is_rejected(self):
        with self.assertRaisesMessage(ValidationError, 'в майбутньому'):
            ImportCase(**case_fields(consent_date=timezone.localdate() + timedelta(days=1))).full_clean()

    def test_personal_data_is_rejected_even_in_a_draft(self):
        samples = ('1HGCM82633A004352', 'AA1234BB', 'АА 1234 ВВ', 'kа5678ie', '+38 (067) 123-45-67', '0671234567',
                   '+48 600 100 200', 'ivan@example.com', '@ivan_petrenko', 't.me/ivan')
        for sample in samples:
            for field in ('title', 'comment'):
                with self.subTest(sample=sample, field=field):
                    with self.assertRaisesMessage(ValidationError, 'персональні дані'):
                        ImportCase(**case_fields(is_active=False, **{field: f'Авто {sample}'})).full_clean()

    def test_ordinary_text_with_figures_is_accepted(self):
        for text in ('Пробіг на 1500 км більший', 'Camry 2019-2020, 2500 см3', 'Фрахт 1 000 000 000',
                     'Різниця 350 $ через курс 41.5', 'Обсяг 10 000 - 12 000'):
            with self.subTest(text=text):
                ImportCase(**case_fields(comment=text)).full_clean()

    def test_admin_is_closed_for_moderator(self):
        self.client.force_login(make_moderator())
        self.assertEqual(self.client.get('/admin/content/importcase/').status_code, 403)

    def test_admin_add_form_warns_about_personal_data(self):
        self.client.force_login(make_admin_role())
        self.assertContains(self.client.get('/admin/content/importcase/add/'), 'Не вказуйте')


def make_post(slug='first', **kw):
    fields = {'title': f'Стаття {slug}', 'summary': 'Коротко', 'body': 'Текст', 'is_published': True, **kw}
    return BlogPost.objects.create(slug=slug, **fields)


class BlogApiTests(CleanCacheTestCase):
    def slugs(self):
        r = APIClient().get(BLOG)
        self.assertEqual(r.status_code, 200)
        return [row['slug'] for row in r.json()['results']]

    def status(self, slug):
        return APIClient().get(f'{BLOG}{slug}/').status_code

    def test_nothing_published_means_empty_list_and_no_texts_in_migrations(self):
        self.assertEqual(self.slugs(), [])
        self.assertFalse(BlogPost.objects.exists())

    def test_published_article_fields(self):
        post = make_post()
        card = APIClient().get(BLOG).json()['results'][0]
        self.assertEqual(set(card), {'slug', 'title', 'summary', 'cover', 'published_at', 'updated_at'})
        self.assertIsNone(card['cover'])
        r = APIClient().get(f'{BLOG}{post.slug}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {**card, 'body': 'Текст'})

    def test_draft_future_marked_and_unknown_are_hidden(self):
        make_post('draft', is_published=False)
        make_post('future', published_at=timezone.now() + timedelta(days=1))
        make_post('marked', summary='перевірити')
        self.assertEqual(self.slugs(), [])
        for slug in ('draft', 'future', 'marked', 'unknown'):
            with self.subTest(slug=slug):
                self.assertEqual(self.status(slug), 404)

    def test_newest_first_and_paginated(self):
        now = timezone.now()
        for n in range(21):
            make_post(f'p{n}', published_at=now - timedelta(days=21 - n))
        first = APIClient().get(BLOG).json()
        self.assertEqual(first['count'], 21)
        self.assertEqual([row['slug'] for row in first['results'][:2]], ['p20', 'p19'])
        second = APIClient().get(BLOG, {'page': 2}).json()
        self.assertEqual([row['slug'] for row in second['results']], ['p0'])

    def test_edit_and_unpublish_drop_the_cached_answers(self):
        post = make_post()
        self.assertEqual(APIClient().get(f'{BLOG}first/').json()['body'], 'Текст')
        post.body = 'Новий текст'
        post.save()
        self.assertEqual(APIClient().get(f'{BLOG}first/').json()['body'], 'Новий текст')
        post.is_published = False
        post.save()
        self.assertEqual(self.slugs(), [])
        self.assertEqual(self.status('first'), 404)

    def test_marker_blocks_publication_but_not_a_draft(self):
        for field in BlogPost.text_fields:
            with self.subTest(field=field):
                post = BlogPost(slug='m', **{'title': 't', 'summary': 's', 'body': 'b', field: '[ПЕРЕВІРИТИ]'})
                post.full_clean()
                post.is_published = True
                with self.assertRaisesMessage(ValidationError, DRAFT_MARKER_ERROR):
                    post.full_clean()


class BlogAdminTests(CleanCacheTestCase):
    ADD = '/admin/content/blogpost/add/'

    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)

    def add(self, cover):
        self.client.force_login(make_admin_role())
        # The mixin grants the model to role=admin without Django permissions.
        return self.client.post(self.ADD, {
            'slug': 'z-obkladynkoiu', 'title': 'Т', 'summary': 'С', 'body': 'Б', 'cover': cover,
            'published_at_0': '2026-01-01', 'published_at_1': '10:00', 'is_published': 'on'})

    def test_cover_is_checked_and_served_with_an_absolute_address(self):
        buf = io.BytesIO()
        Image.new('RGB', (40, 30), 'red').save(buf, format='PNG')
        r = self.add(SimpleUploadedFile('owner name.png', buf.getvalue(), content_type='image/png'))
        self.assertEqual(r.status_code, 302)
        post = BlogPost.objects.get()
        self.assertRegex(post.cover.name, r'^blog/[0-9a-f]{32}\.png$')
        cover = APIClient().get(f'{BLOG}{post.slug}/').json()['cover']
        self.assertEqual(cover, f'http://testserver{post.cover.url}')

    def test_cover_goes_through_the_shared_upload_check(self):
        # A real picture that Django accepts and core/uploads.py does not.
        buf = io.BytesIO()
        Image.new('RGB', (40, 30), 'red').save(buf, format='GIF')
        r = self.add(SimpleUploadedFile('x.gif', buf.getvalue(), content_type='image/gif'))
        self.assertEqual(r.status_code, 200)
        self.assertIn('cover', r.context['adminform'].form.errors)
        self.assertFalse(BlogPost.objects.exists())

    def test_admin_is_closed_for_moderator(self):
        self.client.force_login(make_moderator())
        self.assertEqual(self.client.get('/admin/content/blogpost/').status_code, 403)
