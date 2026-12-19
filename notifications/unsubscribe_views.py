"""One-click unsubscribe endpoints (task 4.9, RFC 8058).

No session and no CSRF: the signed token is the only credential. GET only describes the link (mail scanners
prefetch links, so it must not change anything); POST unsubscribes (idempotent) or, with
{"action": "resubscribe"}, restores the subscription. Any token problem gives the same 400.
"""
from django.contrib.auth import get_user_model
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.throttles import FailOpenScopedRateThrottle

from .email_kinds import KINDS
from .models import EmailUnsubscribe
from .tokens import parse_token

INVALID_LINK = {'detail': 'Недійсне посилання для відписки'}

ResultSerializer = inline_serializer('UnsubscribeState', {
    'kind': serializers.CharField(),
    'topic': serializers.CharField(),
    'unsubscribed': serializers.BooleanField(),
})


def _invalid():
    return Response(INVALID_LINK, status=status.HTTP_400_BAD_REQUEST)


def _resolve(token):
    """(user_id, kind) for a valid token of an existing active user, else None (same answer for every failure)."""
    parsed = parse_token(token)
    if parsed is None:
        return None
    user_id, kind = parsed
    if not get_user_model().objects.filter(pk=user_id, is_active=True, deleted_at__isnull=True).exists():
        return None
    return user_id, kind


def _state(user_id, kind, unsubscribed=None):
    if unsubscribed is None:
        unsubscribed = EmailUnsubscribe.objects.filter(user_id=user_id, kind=kind).exists()
    return {'kind': kind, 'topic': KINDS[kind].topic, 'unsubscribed': unsubscribed}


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
        summary='Опис посилання відписки (стан не змінює)',
        responses={200: ResultSerializer, 400: OpenApiResponse(description='Недійсне посилання')},
    )
    def get(self, request, token):
        resolved = self._resolved
        if resolved is None:
            return _invalid()
        return Response(_state(*resolved))

    @extend_schema(
        summary='Відписатися від виду листів (або повернути підписку)',
        request=inline_serializer('UnsubscribeAction', {'action': serializers.CharField(required=False)}),
        responses={200: ResultSerializer, 400: OpenApiResponse(description='Недійсне посилання')},
    )
    def post(self, request, token):
        resolved = self._resolved
        if resolved is None:
            return _invalid()
        user_id, kind = resolved
        action = request.data.get('action') if hasattr(request.data, 'get') else None
        if action == 'resubscribe':
            EmailUnsubscribe.objects.filter(user_id=user_id, kind=kind).delete()
            return Response(_state(user_id, kind, unsubscribed=False))
        # Form body "List-Unsubscribe=One-Click" (RFC 8058) and an empty POST both mean "unsubscribe".
        EmailUnsubscribe.objects.get_or_create(user_id=user_id, kind=kind)
        return Response(_state(user_id, kind, unsubscribed=True))
