"""Before/after cards of a master (9.74)."""
import os
import shutil
import tempfile
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient

from services.account import anonymize_services_data, export_services_data
from services.models import MAX_WORK_CARDS, ProPhoto, ProProfile, ProStatus, WorkCard
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_pro, make_staff, make_user
from tests.test_uploads import image_bytes


def moderator():
    staff = make_staff()
    staff.groups.add(Group.objects.get(name='Модератори'))
    return staff


def picture():
    return SimpleUploadedFile('work.jpg', image_bytes(gps=True), content_type='image/jpeg')


def form(**extra):
    return {'before': picture(), 'after': picture(), 'text': 'Замінили проводку', 'price_uah': '1200', **extra}


def make_card(profile, **kw):
    defaults = dict(before='services/b.jpg', before_thumbnail='services/bt.jpg', after='services/a.jpg',
                    after_thumbnail='services/at.jpg', text='Робота')
    return WorkCard.objects.create(profile=profile, **{**defaults, **kw})


class WorkTestCase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=root)
        override.enable()
        self.addCleanup(override.disable)
        self.master = make_pro()

    def add(self, user=None, **extra):
        data = {k: v for k, v in form(**extra).items() if v is not None}
        return auth_client(user or self.master.user).post(reverse('service-my-works'), data, format='multipart')

    def patch_card(self, card, data, user=None):
        return auth_client(user or self.master.user).patch(
            reverse('service-my-work', args=[card.pk]), data, format='json')

    def public_works(self):
        response = APIClient().get(reverse('service-pro', args=[self.master.pk]))
        return response.data['works']


class CreateTests(WorkTestCase):
    def test_card_is_stored_without_exif_and_sends_the_profile_to_the_moderator(self):
        revision = self.master.content_revision
        response = self.add()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        card = WorkCard.objects.get()
        for file in (card.before, card.after):
            with Image.open(file.path) as stored:
                self.assertFalse(stored.getexif())
        self.master.refresh_from_db()
        self.assertEqual((self.master.status, self.master.content_revision), (ProStatus.MODERATION, revision + 1))

    def test_both_pictures_and_text_are_required(self):
        for missing in ('before', 'after'):
            self.assertEqual(self.add(**{missing: None}).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.add(text='').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(WorkCard.objects.exists())

    def test_price_is_optional_and_positive(self):
        self.assertEqual(self.add(price_uah='0').status_code, status.HTTP_400_BAD_REQUEST)
        response = self.add(price_uah=None)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(response.data['price_uah'])

    def test_contacts_in_the_text_are_refused(self):
        for text in ('Дзвоніть 067 111 22 33', 'деталі на www.example.com'):
            response = self.add(text=text)
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, text)
            self.assertIn('контактні дані', str(response.data['text']))
        card = make_card(self.master)
        self.assertEqual(self.patch_card(card, {'text': 'me@mail.com'}).status_code, status.HTTP_400_BAD_REQUEST)

    def test_limit_per_master(self):
        for index in range(MAX_WORK_CARDS):
            make_card(self.master, position=index)
        response = self.add()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['detail'], f'Не більше {MAX_WORK_CARDS} робіт.')

    def test_uploads_are_throttled(self):
        with patch.dict('rest_framework.throttling.ScopedRateThrottle.THROTTLE_RATES', {'uploads': '1/hour'}):
            self.add()
            self.assertEqual(self.add().status_code, status.HTTP_429_TOO_MANY_REQUESTS)


class EditTests(WorkTestCase):
    def test_reordering_keeps_the_profile_published_and_new_words_do_not(self):
        first, second = make_card(self.master, position=0), make_card(self.master, position=1)
        self.assertEqual(self.patch_card(second, {'position': 0}).status_code, status.HTTP_200_OK)
        self.assertEqual([card['id'] for card in self.public_works()], [second.pk, first.pk])
        self.patch_card(second, {'text': 'Інший опис'})
        self.master.refresh_from_db()
        self.assertEqual(self.master.status, ProStatus.MODERATION)

    def test_delete_removes_the_files(self):
        self.add()
        card = WorkCard.objects.get()
        paths = [file.path for file in card.files()]
        with self.captureOnCommitCallbacks(execute=True):
            response = auth_client(self.master.user).delete(reverse('service-my-work', args=[card.pk]))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(any(os.path.exists(path) for path in paths))

    def test_foreign_and_anonymous(self):
        card = make_card(self.master)
        stranger = make_pro(make_user()).user
        url = reverse('service-my-work', args=[card.pk])
        self.assertEqual(self.patch_card(card, {'text': 'Чужий'}, stranger).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(auth_client(stranger).delete(url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(APIClient().delete(url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(APIClient().post(reverse('service-my-works')).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.add(make_user()).status_code, status.HTTP_404_NOT_FOUND)

    def test_blocked_master_cannot_add(self):
        self.master.status = ProStatus.BLOCKED
        self.master.save()
        self.assertEqual(self.add().status_code, status.HTTP_403_FORBIDDEN)


class VisibilityAndDataTests(WorkTestCase):
    def test_public_page_and_flag(self):
        make_card(self.master)
        self.assertEqual(len(self.public_works()), 1)
        with override_settings(SERVICE_WORKS_ENABLED=False):
            self.assertEqual(self.public_works(), [])
            self.assertEqual(self.add().status_code, status.HTTP_404_NOT_FOUND)

    def test_exported_and_erased_with_the_account(self):
        self.add()
        card = WorkCard.objects.get()
        paths = [file.path for file in card.files()]
        works = export_services_data(self.master.user)['pro_profile']['works']
        self.assertEqual([w['text'] for w in works], ['Замінили проводку'])
        with self.captureOnCommitCallbacks(execute=True):
            anonymize_services_data(self.master.user)
        self.assertFalse(WorkCard.objects.exists())
        self.assertFalse(any(os.path.exists(path) for path in paths))


class AdminTests(WorkTestCase):
    def test_moderator_sees_both_pictures_and_the_text(self):
        make_card(self.master, text='Фарбування дверей')
        self.client.force_login(moderator())
        page = self.client.get(reverse('admin:services_proprofile_change', args=[self.master.pk]))
        self.assertContains(page, 'services/bt.jpg')
        self.assertContains(page, 'services/at.jpg')
        self.assertContains(page, 'Фарбування дверей')

    def test_moderator_sees_the_older_photos_and_services_too(self):
        ProPhoto.objects.create(profile=self.master, image='services/p.jpg', thumbnail='services/pt.jpg')
        self.client.force_login(moderator())
        page = self.client.get(reverse('admin:services_proprofile_change', args=[self.master.pk]))
        self.assertContains(page, 'services/p.jpg')
        shown = {formset.opts.model: len(formset.forms) for formset in page.context['inline_admin_formsets']}
        self.assertEqual(shown[ProPhoto], 1)
        # The speciality is in the first block of the card, not in an inline.
        self.assertContains(page, f'{self.master.services.get().category.name} — ціна від')

    def test_card_removed_by_a_moderator_takes_its_files(self):
        self.add()
        card = WorkCard.objects.get()
        paths = [file.path for file in card.files()]
        self.client.force_login(moderator())
        url = reverse('admin:services_proprofile_change', args=[self.master.pk])
        data = {}
        for inline in self.client.get(url).context['inline_admin_formsets']:
            management = inline.formset.management_form
            data.update({management.add_prefix(name): value for name, value in management.initial.items()})
            for form_ in inline.formset.forms:
                data[form_.add_prefix('id')] = form_.instance.pk
                data[form_.add_prefix('profile')] = self.master.pk
                if inline.opts.model is WorkCard:
                    data[form_.add_prefix('DELETE')] = 'on'
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, data)
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertFalse(WorkCard.objects.exists())
        self.assertFalse(any(os.path.exists(path) for path in paths))

    def test_files_leave_with_a_profile_deleted_in_the_admin(self):
        self.add()
        paths = [file.path for file in WorkCard.objects.get().files()]
        self.client.force_login(make_staff(superuser=True))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('admin:services_proprofile_delete', args=[self.master.pk]), {'post': 'yes'})
        self.assertFalse(WorkCard.objects.exists())
        self.assertFalse(any(os.path.exists(path) for path in paths))


class ReviewFindingTests(WorkTestCase):
    def test_one_failing_file_does_not_keep_the_others(self):
        self.add()
        card = WorkCard.objects.get()
        names = [file.name for file in card.files()]
        storage = card.before.storage
        real = storage.delete

        def delete(name):
            if name == names[0]:
                raise OSError('locked')
            real(name)

        with patch.object(storage, 'delete', delete), self.captureOnCommitCallbacks(execute=True):
            anonymize_services_data(self.master.user)
        self.assertEqual([storage.exists(name) for name in names], [True, False, False, False])

    def test_new_price_sends_the_profile_to_the_moderator(self):
        card = make_card(self.master, price_uah='100')
        self.assertEqual(self.patch_card(card, {'price_uah': '200'}).status_code, status.HTTP_200_OK)
        self.master.refresh_from_db()
        self.assertEqual(self.master.status, ProStatus.MODERATION)

    def test_blocked_master_can_neither_change_nor_delete_a_card(self):
        card = make_card(self.master)
        ProProfile.objects.filter(pk=self.master.pk).update(status=ProStatus.BLOCKED)
        self.assertEqual(self.patch_card(card, {'text': 'Нове'}).status_code, status.HTTP_403_FORBIDDEN)
        response = auth_client(self.master.user).delete(reverse('service-my-work', args=[card.pk]))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(WorkCard.objects.get().text, 'Робота')
