"""Instagram content publishing through Facebook Login (task 5.6). The only place that calls Meta.

Facebook Login (`graph.facebook.com`) is used because only it can delete a post. Mode `INSTAGRAM_MODE`:
auto/real need both keys, demo sends nothing and returns made-up ids, off disables. The token goes only
into the Authorization header; API messages are never stored or logged, only numeric error codes.
"""
from urllib.parse import urlsplit

import httpx
from django.conf import settings
from django.utils.crypto import salted_hmac

from core.links import site_url
from integrations.base import (
    MODE_DEMO,
    MODE_REAL,
    BaseProvider,
    http_timeout,
    is_placeholder,
    record_error,
    record_success,
)

GRAPH_URL = 'https://graph.facebook.com'
RECENT_MEDIA_LIMIT = 50

TOKEN_REJECTED = 190
NOT_READY = (9007, 2207027)
NO_CONTAINER = (24, 2207008)
# Refusals that concern the whole account: all sending stops for a while.
PAUSING_CODES = (4, 10, 17, 200)  # rate limits (spam protection is 4/2207051) and missing permissions
PAUSING = ((9, 2207042), (25, 2207050))  # (code, subcode): daily limit, restricted account
# «Object does not exist» and «no permission» share this answer: it does not prove the post is gone.
NOT_FOUND_OR_NO_ACCESS = (100, 33)
DEMO_PREFIX = 'demo-'
_TRANSIENT_CODES = (1, 2)


class NetworkError(Exception):
    """No definite answer: the request may or may not have been carried out."""


class ApiError(Exception):
    """Meta refused the request: nothing was done."""

    def __init__(self, code: int = 0, subcode: int = 0):
        super().__init__(f'instagram api error {code}/{subcode}')
        self.code, self.subcode = code, subcode


def public_site_url() -> str:
    """`SITE_URL` if Meta can reach it (https, not this machine), else ''."""
    url = site_url()
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.hostname in (None, 'localhost', '127.0.0.1', '0.0.0.0'):  # noqa: S104 - a host name to compare with, nothing listens on it
        return ''
    return url


class InstagramProvider(BaseProvider):
    key = 'instagram'
    title = 'Instagram'
    env_vars = ('INSTAGRAM_ACCESS_TOKEN', 'IG_USER_ID')
    checklist_anchor = '2.7a'

    def has_credentials(self) -> bool:
        return not any(is_placeholder(getattr(settings, name, '')) for name in self.env_vars)

    def token_hash(self) -> str:
        return salted_hmac('instagram.token', settings.INSTAGRAM_ACCESS_TOKEN, algorithm='sha256').hexdigest()

    def can_publish(self) -> bool:
        """Deleting needs only the keys; publishing also needs a photo link Meta can open."""
        res = self.resolution()
        return res.configured and (res.mode == MODE_DEMO or bool(public_site_url()))

    def status(self):
        from instagram.models import InstagramSettings

        status = super().status()
        if status.mode == MODE_REAL and status.configured and not public_site_url():
            status.configured, status.reason = False, 'Не налаштовано: SITE_URL має бути публічною https-адресою'
        try:
            cfg = InstagramSettings.objects.filter(pk=1).first()
        except Exception:  # noqa: BLE001 - statuses are also built by system checks, before migrations
            cfg = None
        if cfg and self.has_credentials() and cfg.rejected_token_hash == self.token_hash():
            status.configured, status.reason = False, 'Токен відхилено Instagram: замініть INSTAGRAM_ACCESS_TOKEN'
        return status


class RealInstagramProvider(InstagramProvider):
    def _request(self, method: str, path: str, **kwargs) -> dict:
        url = f'{GRAPH_URL}/{settings.INSTAGRAM_API_VERSION}/{path}'
        headers = {'Authorization': f'Bearer {settings.INSTAGRAM_ACCESS_TOKEN}'}
        try:
            response = httpx.request(method, url, headers=headers, timeout=http_timeout(), **kwargs)
        except httpx.HTTPError as exc:
            raise self._failed(NetworkError(type(exc).__name__)) from None
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or response.status_code >= 500:
            raise self._failed(NetworkError(f'http {response.status_code}'))
        error = body.get('error')
        if error or response.status_code >= 400:
            error = error if isinstance(error, dict) else {}
            code, subcode = error.get('code') or 0, error.get('error_subcode') or 0
            if code in _TRANSIENT_CODES or (error.get('is_transient') and code not in PAUSING_CODES):
                raise self._failed(NetworkError(f'transient {code}/{subcode}'))
            raise self._failed(ApiError(code, subcode))
        record_success(self.key)
        return body

    def _failed(self, error: Exception) -> Exception:
        record_error(self.key, error)
        return error

    def _new_id(self, path: str, data: dict) -> str:
        new_id = self._request('POST', path, data=data).get('id')
        if not new_id:
            raise self._failed(NetworkError('no id in the answer'))
        return str(new_id)

    def create_container(self, image_url: str, caption: str, alt_text: str) -> str:
        return self._new_id(f'{settings.IG_USER_ID}/media',
                            {'image_url': image_url, 'caption': caption, 'alt_text': alt_text})

    def container_status(self, container_id: str) -> str:
        return str(self._request('GET', container_id, params={'fields': 'status_code'}).get('status_code') or '')

    def publish(self, container_id: str) -> str:
        return self._new_id(f'{settings.IG_USER_ID}/media_publish', {'creation_id': container_id})

    def recent_media(self) -> list:
        """[(media_id, caption)] of the latest posts of the account."""
        data = self._request('GET', f'{settings.IG_USER_ID}/media',
                             params={'fields': 'id,caption', 'limit': RECENT_MEDIA_LIMIT}).get('data') or []
        return [(str(item['id']), str(item.get('caption') or '')) for item in data if item.get('id')]

    def delete_media(self, media_id: str) -> None:
        if self._request('DELETE', media_id).get('success') is not True:
            raise self._failed(NetworkError('deletion not confirmed'))


class DemoInstagramProvider(InstagramProvider):
    """Sends nothing."""

    def create_container(self, image_url, caption, alt_text) -> str:
        return f'{DEMO_PREFIX}container'

    def container_status(self, container_id) -> str:
        return 'FINISHED'

    def publish(self, container_id) -> str:
        return f'{DEMO_PREFIX}media'

    def recent_media(self) -> list:
        return []

    def delete_media(self, media_id) -> None:
        return None


def get_instagram_provider() -> InstagramProvider | None:
    """The implementation for `INSTAGRAM_MODE`, or None when off or without keys."""
    res = InstagramProvider().resolution()
    if not res.configured:
        return None
    return DemoInstagramProvider() if res.mode == MODE_DEMO else RealInstagramProvider()
