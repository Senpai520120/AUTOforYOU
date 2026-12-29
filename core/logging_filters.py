"""Personal data filter in logs (task 7.2, 12-S8, 01-S14, 23-D107).

`scrub(text)` masks email, phones and secrets in query strings and JSON, and the Authorization/Cookie
headers. Error monitoring (7.6) also uses it in before_send.
`PiiScrubFilter` formats the record and replaces msg/args - the record is not dropped.
`RequestPathFilter` removes the query string from django.request records (4xx/5xx errors).
"""
import logging
import re

MASK = '***'

_SECRET_NAMES = r'(?:token|key|signature|password|secret|code|apikey|api_key|access|refresh|uid|sessionid|csrftoken|jwt)'  # noqa: S105 - names of fields to mask, not a secret
# Personal names in JSON ("first_name": "...") - only in JSON keys, not in text.
_NAME_KEYS = r'(?:first_name|last_name|full_name|name|phone|email|contact_phone|contact_handle)'

_PATTERNS = [
    # Headers and Bearer tokens
    (re.compile(r'(?i)(?:\b|_)(authorization|cookie|set-cookie)\b(["\']?\s*[:=]\s*["\']?)[^"\'\n]+'), rf'\1\2{MASK}'),
    # bare JWT (eyJ...header.payload.signature)
    (re.compile(r'\beyJ[\w-]+\.[\w-]+\.[\w-]+'), MASK),
    (re.compile(r'(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+'), f'Bearer {MASK}'),
    # One-time unsubscribe link (4.9): the token is in the path, not in the query
    (re.compile(r'(?i)(/unsubscribe/)[^\s/?#"\'<>]+'), rf'\1{MASK}'),
    # name=value in query strings and forms
    (re.compile(rf'(?i)\b(\w*{_SECRET_NAMES}\w*)=([^&\s"\']+)'), rf'\1={MASK}'),
    # name='value' / name="value" (arguments in code, frame context in monitoring 7.6)
    (re.compile(rf'(?i)\b(\w*{_SECRET_NAMES}\w*)=(["\'])(.*?)\2'), rf'\1=\2{MASK}\2'),
    # "name": "value" in JSON
    (re.compile(rf'(?i)(["\']\w*{_SECRET_NAMES}\w*["\']\s*:\s*)(["\'])(.*?)\2'), rf'\1\2{MASK}\2'),
    (re.compile(rf'(?i)(["\']{_NAME_KEYS}["\']\s*:\s*)(["\'])(.*?)\2'), rf'\1\2{MASK}\2'),
    # email (including URL-encoded %40)
    (re.compile(r'(?i)[a-z0-9._%+-]+(?:@|%40)[a-z0-9.-]+\.[a-z]{2,}'), MASK),
    # phones: international +\d{9,15} (with spaces, brackets, hyphens) and Ukrainian 380.../0XX...
    (re.compile(r'(?:(?<![\w+])\+|%2B)\d(?:[\s()-]{0,2}\d){8,14}(?!\d)', re.I), MASK),
    # the same numbers of the neighbours without «+» as in local_listings/antispam.py
    (re.compile(r'(?<![\w.,])(?:(?:48|40|42[01])[ -]?\d{3}[ -]?\d{3}[ -]?\d{3}|49\d{10,11}|37[0-3]\d{8})(?!\w)'), MASK),
    (re.compile(r'(?<![\w+])(?:380|\(?0)\d{2}\)?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?!\d)'), MASK),
]


def scrub(text) -> str:
    if not isinstance(text, str):
        text = str(text)
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


class PiiScrubFilter(logging.Filter):
    def filter(self, record):
        try:
            message = record.getMessage()
        except Exception:  # malformed args: do not lose the record
            message = str(record.msg)
        record.msg = scrub(message)
        record.args = ()
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = scrub(record.exc_text)  # Formatter takes the ready exc_text
        return True


class RequestPathFilter(logging.Filter):
    """django.request: path without query and without the request object
(otherwise the formatters print the body and the headers)."""

    def filter(self, record):
        if record.name.startswith('django.request') or record.name.startswith('django.server'):
            request = getattr(record, 'request', None)
            if request is not None:
                record.request = None
            if isinstance(record.args, tuple):
                record.args = tuple(a.split('?', 1)[0] if isinstance(a, str) else a for a in record.args)
        return True
