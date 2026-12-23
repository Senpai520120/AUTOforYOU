"""«Мої майстри» (task 9.64): saving a master, the public counter, the list, export and account deletion."""
from unittest import mock

from django.db import IntegrityError, transaction
from django.db.models.query import QuerySet
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from services.account import export_services_data
from services.models import ProProfile, SavedMaster
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_pro, make_user
from users.services import anonymize_user

API = '/api/v1/services/'


def save_url(profile):
    return f'{API}pros/{profile.pk}/save/'


class SavedMasterTestCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pro = make_pro(display_name='Майстер Петро')
        cls.user = make_user()

    def setUp(self):
        super().setUp()
        self.client = auth_client(self.user)

    def _save(self, user=None, profile=None):
        return SavedMaster.objects.create(user=user or self.user, profile=profile or self.pro)

    def _count(self):
        return APIClient().get(f'{API}pros/{self.pro.pk}/').data['saves_count']


class SaveAndRemoveTests(SavedMasterTestCase):
    def test_anonymous_gets_401_and_changes_nothing(self):
        row = self._save()
        calls = (
            ('post', save_url(self.pro)), ('delete', save_url(self.pro)), ('get', f'{API}saved/'),
            ('get', f'{API}saved/status/?ids={self.pro.pk}'), ('delete', f'{API}saved/{row.pk}/'),
        )
        for method, url in calls:
            with self.subTest(f'{method} {url}'):
                response = getattr(APIClient(), method)(url)
                self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(SavedMaster.objects.count(), 1)

    def test_save_twice_keeps_one_row(self):
        first = self.client.post(save_url(self.pro))
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(first.data, {'saved': True, 'saves_count': 1})
        second = self.client.post(save_url(self.pro))
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.data, {'saved': True, 'saves_count': 1})
        self.assertEqual(SavedMaster.objects.count(), 1)

    def test_parallel_save_that_lost_the_race_is_not_an_error(self):
        self._save()
        real_get, misses = QuerySet.get, []

        def get_before_the_other_commit(queryset, *args, **kwargs):
            if queryset.model is SavedMaster and not misses:
                misses.append(True)
                raise SavedMaster.DoesNotExist
            return real_get(queryset, *args, **kwargs)

        with mock.patch.object(QuerySet, 'get', get_before_the_other_commit):
            response = self.client.post(save_url(self.pro))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(SavedMaster.objects.count(), 1)

    def test_database_refuses_a_second_row(self):
        self._save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._save()

    def test_own_profile_is_refused(self):
        response = auth_client(self.pro.user).post(save_url(self.pro))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(SavedMaster.objects.exists())

    def test_only_a_published_master_of_a_live_account_can_be_saved(self):
        hidden = [make_pro(status=s) for s in ('draft', 'moderation', 'rejected', 'blocked')]
        hidden.append(make_pro(make_user(is_active=False)))
        hidden.append(make_pro(make_user(deletion_scheduled_at=timezone.now())))
        for profile in hidden:
            with self.subTest(profile.pk):
                response = self.client.post(save_url(profile))
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(SavedMaster.objects.exists())

    def test_remove_touches_only_the_callers_row(self):
        other = make_user()
        self._save()
        self._save(user=other)
        response = self.client.delete(save_url(self.pro))
        self.assertEqual(response.data, {'saved': False, 'saves_count': 1})
        self.assertEqual(list(SavedMaster.objects.values_list('user', flat=True)), [other.pk])
        repeated = self.client.delete(save_url(self.pro))
        self.assertEqual(repeated.status_code, status.HTTP_200_OK)

    def test_another_users_record_is_404(self):
        row = self._save(user=make_user())
        response = self.client.delete(f'{API}saved/{row.pk}/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(SavedMaster.objects.filter(pk=row.pk).exists())

    @override_settings(SERVICES_ENABLED=False)
    def test_flag_off_is_404(self):
        row = self._save()
        calls = (
            ('post', save_url(self.pro)), ('delete', save_url(self.pro)), ('get', f'{API}saved/'),
            ('get', f'{API}saved/status/?ids={self.pro.pk}'), ('delete', f'{API}saved/{row.pk}/'),
        )
        for method, url in calls:
            with self.subTest(f'{method} {url}'):
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(SavedMaster.objects.count(), 1)


class CounterAndStateTests(SavedMasterTestCase):
    def test_counts_live_accounts_only_and_follows_the_account(self):
        fans = [make_user() for _ in range(4)]
        for fan in fans:
            self._save(user=fan)
        self.assertEqual(self._count(), 4)
        type(fans[0]).objects.filter(pk=fans[0].pk).update(is_active=False)
        type(fans[0]).objects.filter(pk=fans[1].pk).update(deletion_scheduled_at=timezone.now())
        type(fans[0]).objects.filter(pk=fans[2].pk).update(deleted_at=timezone.now())
        self.assertEqual(self._count(), 1)

    def test_other_joins_do_not_multiply_the_counter(self):
        self.pro.services.create(category_id=self.pro.services.get().category_id + 1, price_from='700')
        self._save()
        self._save(user=make_user())
        rows = APIClient().get(f'{API}pros/').data['results']
        self.assertEqual([row['saves_count'] for row in rows], [2])

    def test_public_answers_carry_the_number_and_nobody(self):
        self._save()
        for url in (f'{API}pros/', f'{API}pros/{self.pro.pk}/'):
            with self.subTest(url):
                for client in (APIClient(), self.client, auth_client(self.pro.user)):
                    content = client.get(url).content.decode()
                    self.assertIn('"saves_count":1', content)
                    self.assertNotIn(self.user.email, content)
                    self.assertNotIn('"saved"', content)

    def test_catalogue_queries_do_not_grow_with_masters(self):
        self._save()
        with self.assertNumQueries(5):
            APIClient().get(f'{API}pros/')
        for _ in range(3):
            self._save(profile=make_pro())
        with self.assertNumQueries(5):
            APIClient().get(f'{API}pros/')

    def test_status_is_the_callers_own(self):
        second = make_pro()
        mine = make_pro(self.user)
        hidden = make_pro(status='draft')
        self._save()
        self._save(user=make_user(), profile=second)
        ids = f'{self.pro.pk},{second.pk},{mine.pk},{hidden.pk},abc,{10 ** 30}'
        response = self.client.get(f'{API}saved/status/?ids={ids}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = {row['id']: (row['saved'], row['own'], row['saves_count']) for row in response.data}
        self.assertEqual(rows, {
            self.pro.pk: (True, False, 1), second.pk: (False, False, 1), mine.pk: (False, True, 0),
        })


class SavedListTests(SavedMasterTestCase):
    def test_list_is_the_callers_own_newest_first(self):
        second = make_pro(display_name='Другий')
        self._save()
        self._save(profile=second)
        self._save(user=make_user(), profile=make_pro(display_name='Чужий'))
        response = self.client.get(f'{API}saved/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 2)
        self.assertEqual([row['master']['display_name'] for row in response.data['results']],
                         ['Другий', 'Майстер Петро'])
        self.assertEqual(response.data['results'][1]['master']['saves_count'], 1)

    def test_unavailable_master_reveals_nothing_but_can_be_removed(self):
        changes = {
            'withdrawn': lambda: ProProfile.objects.filter(pk=self.pro.pk).update(status='draft'),
            'blocked profile': lambda: ProProfile.objects.filter(pk=self.pro.pk).update(status='blocked'),
            'blocked account': lambda: type(self.user).objects.filter(pk=self.pro.user_id).update(is_active=False),
            'deleted account': lambda: anonymize_user(self.pro.user),
        }
        row = self._save()
        for name, change in changes.items():
            with self.subTest(name), transaction.atomic():
                change()
                response = self.client.get(f'{API}saved/')
                self.assertEqual(response.data['results'], [{'id': row.pk, 'master': None}])
                self.assertEqual(export_services_data(self.user)['saved_masters'][0]['master'],
                                 'Майстер більше недоступний')
                transaction.set_rollback(True)
        ProProfile.objects.filter(pk=self.pro.pk).update(status='draft')
        response = self.client.delete(f'{API}saved/{row.pk}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(SavedMaster.objects.exists())

    def test_pagination_and_queries_do_not_grow_with_rows(self):
        self._save()
        with self.assertNumQueries(7):
            self.client.get(f'{API}saved/')
        for _ in range(20):
            self._save(profile=make_pro())
        with self.assertNumQueries(7):
            first = self.client.get(f'{API}saved/')
        self.assertEqual((first.data['count'], len(first.data['results'])), (21, 20))
        second = self.client.get(f'{API}saved/?page=2')
        self.assertEqual(len(second.data['results']), 1)


class AccountDataTests(SavedMasterTestCase):
    def test_export_lists_the_callers_saves_only(self):
        self._save()
        self._save(user=make_user(), profile=make_pro(display_name='Чужий'))
        rows = export_services_data(self.user)['saved_masters']
        self.assertEqual([row['master'] for row in rows], ['Майстер Петро'])
        self.assertEqual(export_services_data(self.pro.user)['saved_masters'], [])

    def test_account_deletion_removes_the_callers_saves_only(self):
        other = make_user()
        self._save()
        self._save(user=other)
        anonymize_user(self.user)
        self.assertEqual(list(SavedMaster.objects.values_list('user', flat=True)), [other.pk])
