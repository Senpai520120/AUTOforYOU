"""Approving a dealer application never changes what a broker, moderator or admin can do."""
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME

from tests.base import CleanCacheTestCase
from tests.factories import make_admin_role, make_broker, make_moderator, make_staff, make_user

from .models import CustomUser, DealerApplication
from .services import PrivilegedApplicantError, approve_application


def apply_as(user):
    return DealerApplication.objects.create(
        user=user, company_name='Авто', full_name='Ім’я', contact_phone='+380501112233')


class ApprovalRoleTests(CleanCacheTestCase):
    def test_role_holders_are_refused_and_nothing_changes(self):
        root = make_staff('root@test.com', superuser=True)
        for user in (make_broker(), make_moderator(), make_admin_role()):
            role = user.role
            application = apply_as(user)
            with self.subTest(role=role):
                with self.assertRaisesMessage(PrivilegedApplicantError, 'спершу зніміть роль'):
                    approve_application(application, root)
                user.refresh_from_db()
                application.refresh_from_db()
                self.assertEqual(
                    (user.role, user.is_verified_dealer, application.status),
                    (role, False, DealerApplication.Status.PENDING),
                )

    def test_admin_action_says_why_and_approves_the_others(self):
        broker, buyer = make_broker(), make_user()
        applications = [apply_as(broker), apply_as(buyer)]
        self.client.force_login(make_staff('root@test.com', superuser=True))
        response = self.client.post('/admin/users/dealerapplication/', {
            'action': '_approve', ACTION_CHECKBOX_NAME: [a.pk for a in applications]}, follow=True)
        self.assertContains(response, 'спершу зніміть роль')
        broker.refresh_from_db()
        buyer.refresh_from_db()
        self.assertEqual((broker.role, broker.is_verified_dealer), (CustomUser.Role.BROKER, False))
        self.assertEqual((buyer.role, buyer.is_verified_dealer), (CustomUser.Role.DEALER, True))
