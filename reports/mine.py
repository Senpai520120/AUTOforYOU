"""9.40: the complaints a person has made, as that person may see them.

Only what the author already knows (the object, the reason, the date) and how the check ended. Nothing about the
moderator, the measure taken or the other side; an object that left the public pages is shown without its content.
"""
from rest_framework import generics, permissions, serializers

from core.c2c import c2c_public_posting_enabled
from local_listings.models import LocalListing
from services import feed
from services.models import ProProfile

from .models import Report
from .serializers import users_with_seller_page

# `checked` is for complaints answered before the outcome was recorded.
STATES = ('new', 'helped', 'no_violation', 'checked')
KINDS = ('listing', 'user', 'review', 'request')


def _state(report: Report) -> str:
    # The status goes first: changed by hand in the admin, it must win over an outcome recorded before.
    if report.status == Report.Status.NEW:
        return 'new'
    if report.status == Report.Status.DISMISSED:
        return 'no_violation'
    if report.action_taken is None:
        return 'checked'
    return 'helped' if report.action_taken else 'no_violation'


def _visible_targets(reports) -> dict[str, set[int]]:
    """Ids of the complained about objects that are still public, one query per kind."""
    masters = {r.pro_review.request.master_id for r in reports if r.pro_review_id}
    request_ids = {r.open_request_id for r in reports if r.open_request_id}
    return {
        'masters': set(ProProfile.objects.public().filter(pk__in=masters).values_list('pk', flat=True))
        if masters else set(),
        'requests': set(feed.live_requests().filter(pk__in=request_ids).values_list('pk', flat=True))
        if request_ids else set(),
        # Only complaints made on the seller page itself: after one made in a dialogue the link would say that
        # the master or the client written to is also this seller.
        'sellers': users_with_seller_page({r.reported_user_id for r in reports if r.from_seller_page}),
    }


def _target(report: Report, visible: dict[str, set[int]]) -> dict:
    if report.listing_id:
        ad = report.listing
        if ad.status != LocalListing.Status.ACTIVE or not c2c_public_posting_enabled():
            return {'kind': 'listing', 'available': False, 'title': '', 'url': ''}
        return {'kind': 'listing', 'available': True, 'title': f'{ad.make} {ad.model} {ad.year}',
                'url': f'/local/{ad.pk}'}
    if report.pro_review_id:
        review, master = report.pro_review, report.pro_review.request.master
        if not review.is_published or master.pk not in visible['masters']:
            return {'kind': 'review', 'available': False, 'title': '', 'url': ''}
        return {'kind': 'review', 'available': True, 'title': master.display_name,
                'url': f'/services/pro/{master.pk}'}
    if report.open_request_id:
        if report.open_request_id not in visible['requests']:
            return {'kind': 'request', 'available': False, 'title': '', 'url': ''}
        request = report.open_request
        return {'kind': 'request', 'available': True, 'title': f'{request.category.name}, {request.city.name}',
                'url': '/me/master-requests/feed'}
    # A person is never named here, and a missing seller page is not reported: it could be a measure against them.
    url = ''
    if report.from_seller_page and report.reported_user_id in visible['sellers']:
        url = f'/sellers/{report.reported_user_id}'
    return {'kind': 'user', 'available': True, 'title': '', 'url': url}


class ReportTargetSerializer(serializers.Serializer):
    kind = serializers.CharField()  # one of KINDS; an enum here renames the schema of other `kind` fields
    available = serializers.BooleanField()
    title = serializers.CharField(allow_blank=True)
    url = serializers.CharField(allow_blank=True)


class MyReportSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    reason = serializers.ChoiceField(choices=Report.Reason.choices)
    reason_label = serializers.CharField(source='get_reason_display')
    created_at = serializers.DateTimeField()
    state = serializers.ChoiceField(choices=STATES)
    target = ReportTargetSerializer()


class MyReportListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = MyReportSerializer

    def get_queryset(self):
        return (
            Report.objects.filter(reporter=self.request.user)
            .select_related(
                'listing', 'pro_review__request__master', 'open_request__category', 'open_request__city')
            .order_by('-created_at', '-pk')
        )

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        visible = _visible_targets(page)
        for report in page:
            report.state = _state(report)
            report.target = _target(report, visible)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)
