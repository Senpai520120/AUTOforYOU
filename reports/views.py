from rest_framework import generics, permissions
from rest_framework.exceptions import Throttled
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle

from local_listings.moderation_notify import REPORT, USER_REPORT, notify_moderators
from users.permissions import IsEmailVerified

from .serializers import ReportCreateSerializer, UserReportCreateSerializer
from .services import autohide_reported_listing

TOO_MANY_REPORTS = 'Забагато скарг, спробуйте пізніше.'


class ReportCreateView(generics.CreateAPIView):
    """Complaint about an ad (4.13, B8): only a signed-in user with a confirmed email, its own ``reports``
limit."""
    serializer_class = ReportCreateSerializer
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'reports'

    def check_throttles(self, request):
        for throttle in self.get_throttles():
            if not throttle.allow_request(request, self):
                wait = throttle.wait()
                if isinstance(throttle, ScopedRateThrottle):
                    # Text without the English «Expected available in…»; Retry-After stays.
                    exc = Throttled(detail=TOO_MANY_REPORTS)
                    exc.wait = None if wait is None else max(1, int(wait))
                    raise exc
                raise Throttled(wait=wait)

    def perform_create(self, serializer):
        report = serializer.save()
        notify_moderators(REPORT, report)  # 4.5b (05-Q9): queued on commit, failures are logged
        autohide_reported_listing(report.listing_id)


class UserReportCreateView(ReportCreateView):
    """9.26: complaint about a person; its own limit ``user_reports``. Nothing happens to the account by itself."""
    serializer_class = UserReportCreateSerializer
    throttle_scope = 'user_reports'

    def perform_create(self, serializer):
        notify_moderators(USER_REPORT, serializer.save())
