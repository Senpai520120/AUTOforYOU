"""
Permission model of AUTOforYOU - the single source of truth.

- buyer: default (registration does not accept a role).
- dealer: only via approval of an application (approve_application), which is
  is_verified_dealer=True. B2B access is determined by the flag, not by role.
- broker, moderator, admin: assigned only by the administrator in the admin
  (actions «Призначити брокером/модератором»); they cannot select themselves.
- is_staff: ONLY access to the Django Admin, not a right to business actions.
- is_superuser: full access.
- Listing moderation: the Django permission local_listings.moderate_locallisting
  (groups «Модератори» and «Адміністратори»), not a role and not is_staff.
- Import dialogs and requests to brokers: broker and admin.
"""
from rest_framework.permissions import BasePermission


def _authed(request):
    return bool(request.user and request.user.is_authenticated)


class IsBroker(BasePermission):
    def has_permission(self, request, view):
        return _authed(request) and request.user.is_broker


class IsBrokerOrAdmin(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return _authed(request) and (u.is_broker or u.is_admin_role)


class IsModerator(BasePermission):
    """role == moderator, admin or superuser."""
    def has_permission(self, request, view):
        u = request.user
        return _authed(request) and (u.is_moderator or u.is_admin_role)


class IsAdminRole(BasePermission):
    def has_permission(self, request, view):
        return _authed(request) and request.user.is_admin_role


class IsVerifiedDealer(BasePermission):
    """The flag set by an approved dealer application (approve_application), not the role."""
    def has_permission(self, request, view):
        return _authed(request) and request.user.is_verified_dealer


class IsEmailVerified(BasePermission):
    """Actions that send data to other people — only with a confirmed email (task 1.6).

    Enabled by the EMAIL_VERIFICATION_REQUIRED flag. Set TOGETHER WITH IsAuthenticated:
    an anonymous user gets a refusal here, and the response code is determined by IsAuthenticated.
    """
    code = 'email_not_verified'
    message = {'detail': 'Підтвердіть email, щоб виконати цю дію.', 'code': 'email_not_verified'}

    def has_permission(self, request, view):
        from django.conf import settings
        if not settings.EMAIL_VERIFICATION_REQUIRED:
            return True
        u = request.user
        return _authed(request) and (u.is_email_verified or u.is_superuser)
