"""Error monitoring via the Sentry protocol (task 7.6, 12-S13).

Adapter: an empty SENTRY_DSN - monitoring is off, sentry_sdk is not even imported; an invalid DSN
writes a warning and does not crash the process. Works with sentry.io and self-hosted GlitchTip (one
variable).

No personal data leaves: send_default_pii=False, before_send/before_breadcrumb pass the text through
core.logging_filters.scrub (7.2), drop cookies, request body, authorization headers and query;
the user is left with the id only.
"""
import logging
import os
import re

from core.logging_filters import scrub

logger = logging.getLogger(__name__)

_enabled = False
_SENSITIVE_HEADERS = {
    'authorization', 'cookie', 'x-csrftoken', 'set-cookie', 'proxy-authorization', 'referer',
    'x-forwarded-for', 'x-real-ip', 'x-api-key',
}
# Query after the path in any event line (request repr, URLs in breadcrumbs and spans): ?q=John+Smith etc.
_QUERY_RE = re.compile(r'(/[^\s\'"?#<>]*)\?[^\s\'"<>]*')

_OUTGOING_RE = re.compile(r'(https?://[^\s/?#\'"]*)[^\s\'"]*')


def is_enabled() -> bool:
    return _enabled


def _strip_query(text: str) -> str:
    return _QUERY_RE.sub(r'\1', text)


def _origin(text: str) -> str:
    """Addresses of outgoing requests without the path: a bot token or the key of a dealer's file may be there."""
    return _OUTGOING_RE.sub(r'\1', text)


def _scrub_value(value):
    if isinstance(value, str):
        return scrub(_strip_query(value))
    if isinstance(value, dict):
        return {k: _scrub_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub_value(v) for v in value]
    return value


def _clean_request(request: dict) -> dict:
    request.pop('cookies', None)
    request.pop('data', None)
    request.pop('env', None)
    request['query_string'] = ''
    if request.get('url'):
        request['url'] = scrub(request['url'].split('?', 1)[0])
    headers = request.get('headers') or {}
    request['headers'] = {
        k: _scrub_value(v) for k, v in headers.items() if k.lower() not in _SENSITIVE_HEADERS
    }
    return request


def _clean_frames(stacktrace):
    for frame in (stacktrace or {}).get('frames') or []:
        frame.pop('vars', None)  # local frame variables: they may contain emails and passwords
        if frame.get('context_line'):
            frame['context_line'] = scrub(frame['context_line'])
        for key in ('pre_context', 'post_context'):
            if frame.get(key):
                frame[key] = [scrub(line) for line in frame[key]]


def before_send(event, hint=None):
    if 'request' in event:
        event['request'] = _clean_request(dict(event['request']))
    user = event.get('user') or {}
    event['user'] = {'id': user['id']} if user.get('id') is not None else {}
    for exc in (event.get('exception') or {}).get('values') or []:
        if exc.get('value'):
            exc['value'] = scrub(exc['value'])
        _clean_frames(exc.get('stacktrace'))
    for thread in (event.get('threads') or {}).get('values') or []:
        _clean_frames(thread.get('stacktrace'))
    if event.get('message'):
        event['message'] = scrub(event['message'])
    logentry = event.get('logentry')
    if logentry:
        if logentry.get('message'):
            logentry['message'] = scrub(logentry['message'])
        if logentry.get('formatted'):
            logentry['formatted'] = scrub(logentry['formatted'])
        logentry['params'] = _scrub_value(logentry.get('params') or [])
    if isinstance(event.get('extra'), dict):
        event['extra'].pop('request', None)  # LoggingIntegration puts the WSGIRequest repr with the query
    for key in ('extra', 'tags', 'contexts'):
        if event.get(key):
            event[key] = _scrub_value(event[key])
    if event.get('transaction'):
        event['transaction'] = _strip_query(event['transaction'])
    for span in event.get('spans') or []:
        if span.get('description'):
            span['description'] = scrub(_strip_query(_origin(span['description'])))
        if span.get('data'):
            span['data'] = _scrub_value(span['data'])
            if isinstance(span['data'].get('url'), str):
                span['data']['url'] = _origin(span['data']['url'])
            span['data'].pop('http.query', None)
    if event.get('breadcrumbs'):
        values = event['breadcrumbs'].get('values') if isinstance(event['breadcrumbs'], dict) else event['breadcrumbs']
        for crumb in values or []:
            before_breadcrumb(crumb)
    return event


def before_breadcrumb(crumb, hint=None):
    if crumb.get('message'):
        crumb['message'] = scrub(_strip_query(crumb['message']))
    if crumb.get('data'):
        data = crumb['data']
        if isinstance(data, dict):
            data = {k: v for k, v in data.items() if k != 'request'}
        data = _scrub_value(data)
        if isinstance(data, dict):
            if isinstance(data.get('url'), str):
                data['url'] = _origin(data['url'].split('?', 1)[0])
            data.pop('http.query', None)
        crumb['data'] = data
    return crumb


def _is_testing() -> bool:
    try:
        from django.conf import settings
        return bool(settings.configured and getattr(settings, 'IS_TESTING', False))
    except Exception:
        return False


def _truthy(value) -> bool:
    return str(value or '').lower() in ('true', '1', 'yes')


def init_monitoring(component: str, env=None) -> bool:
    """Enables monitoring in the process (web / celery / bot). A repeated call is a no-op."""
    global _enabled
    if env is None:
        if _is_testing():
            return False  # tests do not start the real SDK, even if SENTRY_DSN is in .env
        env = os.environ
    if _enabled:
        return True
    dsn = env.get('SENTRY_DSN', '').strip()
    if not dsn:
        logger.info('error monitoring disabled (SENTRY_DSN not set)')
        return False
    try:
        import sentry_sdk
        from sentry_sdk.integrations.celery import CeleryIntegration
        from sentry_sdk.integrations.django import DjangoIntegration
        from sentry_sdk.integrations.logging import LoggingIntegration

        debug = _truthy(env.get('DEBUG'))
        sentry_sdk.init(
            dsn=dsn,
            environment=env.get('SENTRY_ENVIRONMENT', '') or ('development' if debug else 'production'),
            release=env.get('SENTRY_RELEASE', '') or env.get('IMAGE_TAG', '') or None,
            traces_sample_rate=float(env.get('SENTRY_TRACES_SAMPLE_RATE', '') or 0),
            send_default_pii=False,
            max_request_body_size='never',
            include_local_variables=False,
            before_send=before_send,
            # Transactions (with SENTRY_TRACES_SAMPLE_RATE>0) do not bypass before_send - the same filter.
            before_send_transaction=before_send,
            before_breadcrumb=before_breadcrumb,
            integrations=[
                DjangoIntegration(),
                CeleryIntegration(),
                # ERROR and logger.exception are events; WARNING and above are breadcrumbs only.
                LoggingIntegration(level=logging.WARNING, event_level=logging.ERROR),
            ],
        )
        sentry_sdk.set_tag('component', component)
    except Exception as exc:  # BadDsn and others: the site works without monitoring
        logger.warning('error monitoring not enabled: %s', type(exc).__name__)
        return False
    _enabled = True
    logger.info('error monitoring enabled (component=%s)', component)
    return True


def capture_message(message: str, level: str = 'error', extra: dict | None = None) -> bool:
    """Send an event. When monitoring is off - no-op, returns False."""
    if not _enabled:
        return False
    import sentry_sdk

    with sentry_sdk.new_scope() as scope:
        for key, value in (extra or {}).items():
            if key == 'component':
                scope.set_tag('component', value)
            scope.set_extra(key, _scrub_value(value))
        sentry_sdk.capture_message(scrub(message), level=level)
    return True
