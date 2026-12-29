from rest_framework.permissions import BasePermission

from core.modules import module_enabled


def can_view_wholesale(user):
    """
    Wholesale is visible to verified dealers and administrators (role=admin+is_staff
    or superuser). is_staff alone gives no rights: broker and moderator have it
    only for access to the Django Admin.
    """
    return bool(
        user
        and user.is_authenticated
        and (user.is_verified_dealer or user.is_admin_role)
    )


def can_see_wholesale(user):
    # Wholesale lots need both the right of the role and the B2B module (task 2.8).
    return module_enabled('b2b') and can_view_wholesale(user)


class IsVerifiedDealerOrAdmin(BasePermission):
    """Wholesale content is visible only to verified dealers and administrators."""
    message = 'Доступ лише для верифікованих перекупників.'

    def has_permission(self, request, view):
        return can_view_wholesale(request.user)
