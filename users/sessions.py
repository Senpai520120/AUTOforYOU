"""Signed-in devices (ROADMAP 9.15).

A session is one sign-in: its random `sid` claim survives refresh rotation, and a token whose row is
gone is refused. Kept per session: the device in plain words and the last refresh. No IP, no raw
User-Agent; rows go on logout, or a day at most after the refresh token has expired.
"""
import uuid

from django.conf import settings
from django.utils import timezone
from rest_framework_simplejwt.settings import api_settings

from .models import UserSession

SESSION_ID_CLAIM = 'sid'
UNKNOWN_DEVICE = 'Невідомий пристрій'

# The first match wins: Edge, Opera and Samsung also call themselves Chrome, and Chrome calls itself Safari.
_BROWSERS = (
    (('Edg/', 'EdgA/', 'EdgiOS/'), 'Edge'),
    (('OPR/',), 'Opera'),
    (('SamsungBrowser/',), 'Samsung Internet'),
    (('Firefox/', 'FxiOS/'), 'Firefox'),
    (('Chrome/', 'CriOS/'), 'Chrome'),
    (('Safari/',), 'Safari'),
)
_SYSTEMS = (
    (('iPhone',), 'iPhone'),
    (('iPad',), 'iPad'),
    (('Android',), 'Android'),
    (('Windows',), 'Windows'),
    (('Mac OS X', 'Macintosh'), 'macOS'),
    (('CrOS',), 'ChromeOS'),
    (('Linux',), 'Linux'),
)


def _first_match(user_agent, table):
    return next((name for marks, name in table if any(mark in user_agent for mark in marks)), '')


def device_label(user_agent):
    names = (_first_match(user_agent, _BROWSERS), _first_match(user_agent, _SYSTEMS))
    return ', '.join(filter(None, names)) or UNKNOWN_DEVICE


def _expiry_cutoff():
    return timezone.now() - api_settings.REFRESH_TOKEN_LIFETIME


def start_session(token, user, request):
    """Records the device and writes the session id into the refresh token."""
    session = UserSession.objects.create(
        user=user, sid=uuid.uuid4().hex, device=device_label(request.META.get('HTTP_USER_AGENT', '')),
        refresh_jti=token[api_settings.JTI_CLAIM],
    )
    token[SESSION_ID_CLAIM] = session.sid


def sid_required():
    """Tokens issued before 9.15 carry no session id and are accepted only until SID_REQUIRED_FROM."""
    return timezone.now().date() >= settings.SID_REQUIRED_FROM


def is_ended(token, user):
    sid = token.get(SESSION_ID_CLAIM)
    if sid is None:
        return sid_required()
    return not UserSession.objects.filter(user=user, sid=sid).exists()


def touch_session(sid, user):
    """False if the session has been ended."""
    return bool(UserSession.objects.filter(user=user, sid=sid).update(last_seen_at=timezone.now()))


def current_token_after(sid, jti):
    """The jti of the current refresh token if `jti` is the one it replaced, otherwise None."""
    return UserSession.objects.filter(sid=sid, previous_refresh_jti=jti).values_list('refresh_jti', flat=True).first()


def record_rotation(sid, *, previous, current):
    UserSession.objects.filter(sid=sid).update(previous_refresh_jti=previous, refresh_jti=current)


def end_session_of(token):
    sid = token.get(SESSION_ID_CLAIM)
    if sid is not None:
        UserSession.objects.filter(sid=sid).delete()


def active_sessions(user):
    return UserSession.objects.filter(user=user, last_seen_at__gt=_expiry_cutoff()).order_by('-last_seen_at', '-pk')


def purge_expired():
    UserSession.objects.filter(last_seen_at__lte=_expiry_cutoff()).delete()
