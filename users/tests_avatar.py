"""Profile photo: upload and removal, file cleanup, moderation, and who sees it."""

import io
import os
import shutil
import tempfile
import time
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import Permission
from django.contrib.messages import get_messages
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from audit.models import AuditAction, AuditLog
from local_listings.moderation_notify import notify_avatar_removed
from messaging.models import MessagingPreference
from messaging.services import get_or_create_conversation
from notifications.models import Notification
from reports.models import Report
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_local_listing,
    make_moderator,
    make_pro,
    make_staff,
    make_user,
)
from users.avatars import remove_avatar, set_avatar
from users.export import build_user_export
from users.services import anonymize_user
from users.tasks import purge_orphan_avatars

URL = "/api/v1/auth/profile/avatar/"
PROFILE = "/api/v1/auth/profile/"
CONVERSATIONS = "/api/v1/messages/conversations/"
SEND = "integrations.tasks.send_notification.delay"
GPS_IFD = 0x8825


def picture(width=600, height=400, fmt="JPEG", name="Ivan_Petrenko.jpg", exif=None):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 30)).save(buffer, format=fmt, **({"exif": exif} if exif else {}))
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def geotagged():
    exif = Image.Exif()
    exif[0x010F] = "SecretCamera"
    exif[GPS_IFD] = {1: "N", 2: (50.0, 27.0, 0.0)}
    return picture(exif=exif.tobytes())


class _Base(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.enterContext(override_settings(MEDIA_ROOT=media))
        self.user = make_user(first_name="Олег", last_name="Коваль")

    def upload(self, user=None, file=None):
        with self.captureOnCommitCallbacks(execute=True):
            return auth_client(user or self.user).post(URL, {"image": file or picture()}, format="multipart")

    def with_photo(self, user=None):
        user = user or self.user
        response = self.upload(user)
        self.assertEqual(response.status_code, 200, response.content)
        user.refresh_from_db()
        return user

    def files(self, user=None):
        user = user or self.user
        return [user.avatar.name, user.avatar_thumbnail.name]


class UploadTests(_Base):
    def test_guest_gets_401_on_upload(self):
        response = APIClient().post(URL, {"image": picture()}, format="multipart")
        self.assertEqual(response.status_code, 401)

    def test_guest_gets_401_on_removal(self):
        self.assertEqual(APIClient().delete(URL).status_code, 401)

    def test_stores_a_square_and_a_small_copy_under_random_names(self):
        response = self.upload()
        self.assertEqual(response.status_code, 200, response.content)
        self.user.refresh_from_db()
        with Image.open(self.user.avatar) as full, Image.open(self.user.avatar_thumbnail) as small:
            self.assertEqual((full.size, small.size), ((400, 400), (128, 128)))
        self.assertRegex(self.user.avatar.name, r"^avatars/[0-9a-f]{32}\.jpg$")
        self.assertRegex(self.user.avatar_thumbnail.name, r"^avatars/thumbs/[0-9a-f]{32}\.jpg$")
        self.assertEqual(response.data["avatar_url"], f"http://testserver{self.user.avatar_thumbnail.url}")
        self.assertEqual(response.data["avatar_full_url"], f"http://testserver{self.user.avatar.url}")

    def test_a_large_picture_is_reduced(self):
        self.upload(file=picture(1500, 1200))
        self.user.refresh_from_db()
        with Image.open(self.user.avatar) as full:
            self.assertEqual(full.size, (512, 512))

    def test_the_place_and_the_camera_are_removed(self):
        self.upload(file=geotagged())
        self.user.refresh_from_db()
        for file in (self.user.avatar, self.user.avatar_thumbnail):
            with file.open("rb") as stored:
                data = stored.read()
            self.assertNotIn(b"SecretCamera", data)
            with Image.open(io.BytesIO(data)) as image:
                self.assertEqual(dict(image.getexif()), {})

    def test_text_with_an_image_name_is_refused(self):
        fake = SimpleUploadedFile("me.jpg", b"<script>alert(1)</script>", content_type="image/jpeg")
        response = self.upload(file=fake)
        self.assertEqual(response.status_code, 400)
        self.assertIn("не є зображенням", str(response.data["detail"]))
        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)

    def test_request_without_a_file_is_refused(self):
        self.assertEqual(auth_client(self.user).post(URL, {}, format="multipart").status_code, 400)

    def test_too_small_picture_is_refused(self):
        response = self.upload(file=picture(600, 199))
        self.assertEqual(response.status_code, 400)
        self.assertIn("замале", str(response.data["detail"]))

    @override_settings(UPLOAD_IMAGE_MAX_SIZE_MB=1)
    def test_too_large_file_is_refused(self):
        big = SimpleUploadedFile("big.jpg", b"\xff\xd8" + os.urandom(1024 * 1024), content_type="image/jpeg")
        response = self.upload(file=big)
        self.assertEqual(response.status_code, 400)
        self.assertIn("завеликий", str(response.data["detail"]))

    def test_another_account_is_never_touched(self):
        owner = self.with_photo()
        stored = self.files(owner)
        other = make_user()
        with self.captureOnCommitCallbacks(execute=True):
            auth_client(other).delete(f"{URL}?user={owner.pk}")
        self.upload(other, picture())
        owner.refresh_from_db()
        self.assertEqual(self.files(owner), stored)
        self.assertTrue(all(map(default_storage.exists, stored)))

    def test_replacing_removes_the_old_files(self):
        old = self.files(self.with_photo())
        new = self.files(self.with_photo())
        self.assertFalse(any(map(default_storage.exists, old)))
        self.assertTrue(all(map(default_storage.exists, new)))

    def test_removal_removes_the_files_and_may_be_repeated(self):
        old = self.files(self.with_photo())
        with self.captureOnCommitCallbacks(execute=True):
            response = auth_client(self.user).delete(URL)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["avatar_url"])
        self.assertFalse(any(map(default_storage.exists, old)))
        self.assertEqual(auth_client(self.user).delete(URL).status_code, 200)

    def test_files_stay_until_the_change_is_committed(self):
        old = self.files(self.with_photo())
        with self.captureOnCommitCallbacks():
            auth_client(self.user).delete(URL)
        self.assertTrue(all(map(default_storage.exists, old)))

    def test_uploads_have_a_limit(self):
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {"uploads": "1/hour"}):
            self.assertEqual(self.upload().status_code, 200)
            self.assertEqual(self.upload().status_code, 429)


class AccountDataTests(_Base):
    def test_anonymisation_removes_the_files(self):
        old = self.files(self.with_photo())
        with self.captureOnCommitCallbacks(execute=True):
            anonymize_user(self.user)
        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)
        self.assertFalse(self.user.avatar_thumbnail)
        self.assertFalse(any(map(default_storage.exists, old)))

    def test_a_late_upload_leaves_nothing_on_an_anonymised_account(self):
        stale = type(self.user).objects.get(pk=self.user.pk)
        with self.captureOnCommitCallbacks(execute=True):
            anonymize_user(self.user)
        set_avatar(stale, picture())
        stale.refresh_from_db()
        self.assertFalse(stale.avatar)
        self.assertEqual(default_storage.listdir('')[0], [])

    def test_deleting_the_row_removes_the_files(self):
        user = self.with_photo(make_user())
        old = self.files(user)
        with self.captureOnCommitCallbacks(execute=True):
            user.delete()
        self.assertFalse(any(map(default_storage.exists, old)))

    def test_export_holds_the_link(self):
        user = self.with_photo()
        self.assertEqual(build_user_export(user)["profile"]["avatar"], user.avatar.url)
        self.assertEqual(build_user_export(make_user())["profile"]["avatar"], "")


class OrphanFileTests(_Base):
    def store(self, name, *, age_hours=48):
        default_storage.save(name, ContentFile(b'x'))
        moment = time.time() - age_hours * 3600
        os.utime(default_storage.path(name), (moment, moment))
        return name

    def age(self, names):
        moment = time.time() - 48 * 3600
        for name in names:
            os.utime(default_storage.path(name), (moment, moment))

    def test_without_any_photo_there_is_nothing_to_do(self):
        self.assertEqual(purge_orphan_avatars(), 0)

    def test_an_old_file_nobody_refers_to_is_removed(self):
        orphans = [self.store('avatars/lost.jpg'), self.store('avatars/thumbs/lost.jpg')]
        self.assertEqual(purge_orphan_avatars(), 2)
        self.assertFalse(any(map(default_storage.exists, orphans)))

    def test_photos_in_use_fresh_files_and_other_folders_stay(self):
        used = self.files(self.with_photo())
        self.age(used)
        kept = [
            *used,
            self.store('avatars/fresh.jpg', age_hours=23),
            self.store('local_listings/old.jpg'),
            self.store('old.jpg'),
        ]
        self.assertEqual(purge_orphan_avatars(), 0)
        self.assertTrue(all(map(default_storage.exists, kept)))

    def test_one_file_that_fails_does_not_stop_the_rest(self):
        names = [self.store(f'avatars/{letter}.jpg') for letter in 'abc']
        delete = FileSystemStorage.delete

        def broken(storage, name):
            if name == 'avatars/b.jpg':
                raise PermissionError('locked')
            delete(storage, name)

        with mock.patch.object(FileSystemStorage, 'delete', broken), self.assertLogs('users.avatars', 'WARNING'):
            self.assertEqual(purge_orphan_avatars(), 2)
        self.assertEqual([default_storage.exists(name) for name in names], [False, True, False])

    def test_the_task_runs_daily(self):
        entry = settings.CELERY_BEAT_SCHEDULE['purge-orphan-avatars-daily']
        self.assertEqual(entry['task'], purge_orphan_avatars.name)


class VisibilityTests(_Base):
    def setUp(self):
        super().setUp()
        self.seller = self.with_photo()
        self.listing = make_local_listing(self.seller)

    def expected(self):
        return f"http://testserver{self.seller.avatar_thumbnail.url}"

    def shown(self):
        ad = APIClient().get(f"/api/v1/local/listings/{self.listing.pk}/")
        page = APIClient().get(f"/api/v1/local/sellers/{self.seller.pk}/")
        self.assertEqual((ad.status_code, page.status_code), (200, 200))
        return [ad.data["seller_avatar_url"], page.data["avatar_url"]]

    def test_shown_next_to_the_name_of_a_seller(self):
        self.assertEqual(self.shown(), [self.expected()] * 2)

    def test_a_banned_seller_has_no_photo(self):
        type(self.seller).objects.filter(pk=self.seller.pk).update(is_banned=True)
        self.assertEqual(self.shown(), [None, None])

    def test_a_deleted_or_inactive_account_has_no_photo(self):
        from users.display import public_avatar_url

        self.seller.deleted_at = timezone.now()
        self.assertIsNone(public_avatar_url(self.seller))
        self.seller.deleted_at, self.seller.is_active = None, False
        self.assertIsNone(public_avatar_url(self.seller))

    def test_a_banned_seller_has_no_photo_in_a_dialog(self):
        buyer = make_user(first_name='Богдан')
        get_or_create_conversation(buyer, 'local', self.listing.pk, 'Добрий день')
        type(self.seller).objects.filter(pk=self.seller.pk).update(is_banned=True)
        client = auth_client(buyer)
        row = client.get(CONVERSATIONS).data['results'][0]
        self.assertIsNone(row['other_participant']['avatar_url'])
        detail = client.get(f'{CONVERSATIONS}{row["id"]}/').data
        self.assertEqual([p['avatar_url'] for p in detail['participants']], [None, None])

    def test_the_other_side_of_a_dialog_is_shown_with_it(self):
        buyer = make_user(first_name="Богдан")
        get_or_create_conversation(buyer, "local", self.listing.pk, "Добрий день")
        row = auth_client(buyer).get(CONVERSATIONS).data["results"][0]
        self.assertEqual(row["other_participant"]["avatar_url"], self.expected())
        detail = auth_client(buyer).get(f'{CONVERSATIONS}{row["id"]}/')
        self.assertEqual(
            {p['display_name']: p['avatar_url'] for p in detail.data['participants']},
            {'Олег К.': self.expected(), 'Богдан': None})
        seen_by_seller = auth_client(self.seller).get(CONVERSATIONS).data["results"][0]
        self.assertIsNone(seen_by_seller["other_participant"]["avatar_url"])

    def test_a_master_is_never_shown_with_the_account_photo(self):
        make_pro(self.seller, display_name="Петро Електрик")
        MessagingPreference.objects.create(user=self.seller, direct_messages="everyone")
        client = auth_client(make_user())
        response = client.post(
            "/api/v1/messages/direct/", {"master": self.seller.pro_profile.pk, "text": "Добрий день"}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        other = client.get(CONVERSATIONS).data["results"][0]["other_participant"]
        self.assertEqual((other["display_name"], other["avatar_url"]), ("Петро Електрик", None))

    def test_the_number_of_queries_does_not_grow_with_the_dialogs(self):
        reader = auth_client(self.seller)

        def count():
            with CaptureQueriesContext(connection) as queries:
                rows = reader.get(CONVERSATIONS).data["results"]
            return len(queries), len(rows)

        def write():
            buyer = self.with_photo(make_user())
            get_or_create_conversation(buyer, "local", self.listing.pk, "Добрий день")

        write()
        before, one = count()
        write()
        write()
        after, three = count()
        self.assertEqual((one, three), (1, 3))
        self.assertEqual(after, before)


class ModerationTests(_Base):
    CHANGELIST = "/admin/reports/report/"
    USERS = "/admin/users/customuser/"

    def setUp(self):
        super().setUp()
        self.target = self.with_photo()
        self.old = self.files(self.target)
        self.reporter = make_user()
        make_local_listing(self.target)
        self.photo_report = Report.objects.create(
            reporter=self.reporter, reported_user=self.target, reason=Report.Reason.PROFILE_PHOTO
        )
        self.other_report = Report.objects.create(
            reporter=make_user(), reported_user=self.target, reason=Report.Reason.FRAUD
        )

    def act(self, actor, url, action, ids):
        self.client.force_login(actor)
        with mock.patch(SEND), self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                url, {"action": action, "_selected_action": ids, "reason": "Чуже фото", "apply": "1"}
            )

    def has_photo(self):
        self.target.refresh_from_db()
        return bool(self.target.avatar)

    def test_the_reason_is_offered_for_a_person_only(self):
        seller = make_user()
        listing = make_local_listing(seller)
        client = auth_client(make_user())
        about_person = client.post(
            "/api/v1/reports/users/", {"user": seller.pk, "reason": "profile_photo"}, format="json"
        )
        about_ad = client.post("/api/v1/reports/", {"listing": listing.pk, "reason": "profile_photo"}, format="json")
        self.assertEqual(about_person.status_code, 201, about_person.content)
        self.assertEqual(about_ad.status_code, 400, about_ad.content)

    def test_moderator_removes_the_photo_from_a_complaint(self):
        moderator = make_moderator()
        moderator.user_permissions.add(
            *Permission.objects.filter(codename__in=["view_report", "change_report"], content_type__app_label="reports")
        )
        response = self.act(moderator, self.CHANGELIST, "remove_reported_photo", [self.photo_report.pk])
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.has_photo())
        self.assertFalse(any(map(default_storage.exists, self.old)))
        self.photo_report.refresh_from_db()
        self.other_report.refresh_from_db()
        self.assertEqual((self.photo_report.status, self.other_report.status), ("reviewed", "new"))
        row = AuditLog.objects.get(action=AuditAction.USER_AVATAR_REMOVE)
        self.assertEqual((row.actor_id, row.target_id, row.reason), (moderator.pk, str(self.target.pk), "Чуже фото"))
        self.assertTrue(Notification.objects.filter(user=self.target, type="account_warning").exists())

    def test_staff_without_the_moderation_right_cannot_remove_it_from_a_complaint(self):
        clerk = make_staff()
        clerk.user_permissions.add(
            *Permission.objects.filter(codename__in=["view_report", "change_report"], content_type__app_label="reports")
        )
        self.act(clerk, self.CHANGELIST, "remove_reported_photo", [self.photo_report.pk])
        self.assertTrue(self.has_photo())

    def test_staff_without_the_moderation_right_cannot_remove_it_from_the_user_list(self):
        clerk = make_staff()
        clerk.user_permissions.add(*Permission.objects.filter(codename__in=["view_customuser", "change_customuser"]))
        self.act(clerk, self.USERS, "remove_photos", [self.target.pk])
        self.assertTrue(self.has_photo())

    def test_superuser_removes_it_from_the_user_list(self):
        self.act(make_staff(superuser=True), self.USERS, "remove_photos", [self.target.pk])
        self.assertFalse(self.has_photo())

    def moderator(self):
        moderator = make_moderator()
        moderator.user_permissions.add(*Permission.objects.filter(
            codename__in=['view_report', 'change_report', 'view_customuser', 'change_customuser']))
        return moderator

    def test_a_moderator_cannot_remove_the_photo_of_staff_from_a_complaint(self):
        moderator = self.moderator()
        for extra in ({'is_staff': True}, {'is_superuser': True}):
            with self.subTest(**extra):
                type(self.target).objects.filter(pk=self.target.pk).update(
                    **{'is_staff': False, 'is_superuser': False, **extra})
                self.act(moderator, self.CHANGELIST, 'remove_reported_photo', [self.photo_report.pk])
                self.assertTrue(self.has_photo())

    def test_a_moderator_cannot_remove_the_photo_of_staff_from_the_user_list(self):
        moderator = self.moderator()
        for extra in ({'is_staff': True}, {'is_superuser': True}):
            with self.subTest(**extra):
                type(self.target).objects.filter(pk=self.target.pk).update(
                    **{'is_staff': False, 'is_superuser': False, **extra})
                self.act(moderator, self.USERS, 'remove_photos', [self.target.pk])
                self.assertTrue(self.has_photo())

    def test_removal_from_the_user_list_answers_the_photo_complaints(self):
        self.act(self.moderator(), self.USERS, 'remove_photos', [self.target.pk])
        self.assertFalse(self.has_photo())
        self.photo_report.refresh_from_db()
        self.other_report.refresh_from_db()
        self.assertEqual(
            (self.photo_report.status, self.photo_report.decision, self.other_report.status),
            ('reviewed', 'warning', 'new'))

    def test_a_photo_already_gone_still_answers_the_complaint_without_a_warning(self):
        with self.captureOnCommitCallbacks(execute=True):
            remove_avatar(self.target)
        response = self.act(self.moderator(), self.CHANGELIST, 'remove_reported_photo', [self.photo_report.pk])
        self.photo_report.refresh_from_db()
        self.assertEqual((self.photo_report.status, self.photo_report.decision), ('reviewed', ''))
        self.assertFalse(Notification.objects.filter(user=self.target, type='account_warning').exists())
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.USER_AVATAR_REMOVE).exists())
        texts = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertIn('Фото вже не було: 1', texts[0])

    def test_the_notice_survives_an_account_without_an_email(self):
        for email in ('', None):
            with self.subTest(email=email):
                self.target.email = email
                with mock.patch(SEND), mock.patch('local_listings.moderation_notify.send_email') as send, \
                        self.captureOnCommitCallbacks(execute=True):
                    notify_avatar_removed(self.target, 'Чуже фото')
                send.assert_not_called()
        self.assertEqual(Notification.objects.filter(user=self.target, type='account_warning').count(), 2)

    def test_the_complaint_shows_the_photo(self):
        self.client.force_login(make_staff(superuser=True))
        response = self.client.get(f"{self.CHANGELIST}{self.photo_report.pk}/change/")
        self.assertContains(response, self.target.avatar_thumbnail.url)
