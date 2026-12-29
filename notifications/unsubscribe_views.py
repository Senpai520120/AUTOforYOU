"""One-click unsubscribe endpoints (task 4.9, RFC 8058).

No session and no CSRF: the signed token is the only credential. GET only describes the link (mail scanners
prefetch links, so it must not change anything); POST unsubscribes (idempotent) or, with
{"action": "resubscribe"}, restores the subscription (not for the link of a saved search). Any token problem
gives the same 400.
"""
from django.contrib.auth import get_user_model
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.throttles import FailOpenScopedRateThrottle
from leads import client_mail
from saved_searches import emails as search_mail

from .email_kinds import KINDS
from .models import EmailUnsubscribe
from .tokens import parse_lead_token, parse_search_token, parse_token

INVALID_LINK = {'detail': 'Недійсне посилання для відписки'}
NO_RESUBSCRIBE = {'detail': 'Увімкнути ці листи можна в кабінеті'}

ResultSerializer = inline_serializer('UnsubscribeState', {
    'kind': serializers.CharField(),
    'topic': serializers.CharField(),
    'unsubscribed': serializers.BooleanField(),
})


def _invalid():
    return Response(INVALID_LINK, status=status.HTTP_400_BAD_REQUEST)


class _UserKind:
    """Opt-out of one email kind of a registered user."""

    def __init__(self, user_id, kind):
        self.user_id, self.kind, self.topic = user_id, kind, KINDS[kind].topic

    def is_unsubscribed(self):
        return EmailUnsubscribe.objects.filter(user_id=self.user_id, kind=self.kind).exists()

    def set_unsubscribed(self, value):
        if value:
            EmailUnsubscribe.objects.get_or_create(user_id=self.user_id, kind=self.kind)
        else:
            EmailUnsubscribe.objects.filter(user_id=self.user_id, kind=self.kind).delete()


def _active_user(user_id):
    return get_user_model().objects.filter(pk=user_id, is_active=True, deleted_at__isnull=True).exists()


def _resolve(token):
    """Subscription for a valid token of an existing user, search or request, else None (same answer for every
    failure)."""
    if parsed := parse_token(token):
        user_id, kind = parsed
        return _UserKind(user_id, kind) if _active_user(user_id) else None
    if parsed := parse_search_token(token):
        search_id, user_id = parsed
        return search_mail.mailing_subscription(search_id, user_id) if _active_user(user_id) else None
    lead_id = parse_lead_token(token)
    return None if lead_id is None else client_mail.mailing_subscription(lead_id)


def _state(subscription, unsubscribed):
    return {'kind': subscription.kind, 'topic': subscription.topic, 'unsubscribed': unsubscribed}


@extend_schema(tags=['notifications'])
class UnsubscribeView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []  # no session, no CSRF: the signed token is the credential
    throttle_classes = [FailOpenScopedRateThrottle]
    throttle_scope = 'unsubscribe'
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def check_throttles(self, request):
        # Only bad links are rate-limited (guessing tokens). RFC 8058 one-click POSTs come from a few mail-provider
        # IPs for many recipients, and a valid token can only toggle its own user's opt-out, so they are not limited.
        self._resolved = _resolve(self.kwargs.get('token', ''))
        if self._resolved is None:
            super().check_throttles(request)

    @extend_schema(
        summary='Description of the unsubscribe link (does not change the state)',
        responses={200: ResultSerializer, 400: OpenApiResponse(description='Invalid link')},
    )
    def get(self, request, token):
        subscription = self._resolved
        if subscription is None:
            return _invalid()
        return Response(_state(subscription, subscription.is_unsubscribed()))

    @extend_schema(
        summary='Unsubscribe from a type of emails (or restore the subscription)',
        request=inline_serializer('UnsubscribeAction', {'action': serializers.CharField(required=False)}),
        responses={200: ResultSerializer, 400: OpenApiResponse(description='Invalid link')},
    )
    def post(self, request, token):
        subscription = self._resolved
        if subscription is None:
            return _invalid()
        action = request.data.get('action') if hasattr(request.data, 'get') else None
        # Form body "List-Unsubscribe=One-Click" (RFC 8058) and an empty POST both mean "unsubscribe".
        unsubscribed = action != 'resubscribe'
        if not unsubscribed and not getattr(subscription, 'can_resubscribe', True):
            return Response(NO_RESUBSCRIBE, status=status.HTTP_400_BAD_REQUEST)
        subscription.set_unsubscribed(unsubscribed)
        return Response(_state(subscription, unsubscribed))
