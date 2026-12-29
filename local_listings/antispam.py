"""Anti-spam detection for listings and messages.

What counts as a contact:
- phone: Ukrainian numbers with any grouping (+380XXXXXXXXX, 380XXXXXXXXX, 0XX XXX XX XX, (0XX) XXX-XX-XX,
  0XX.XXX.XX.XX) and international ones starting with + or 00
  NOT triggered by: year (4 digits), mileage (<=7 digits without phone pattern),
  price (standalone numbers), engine cc (3-4 digits).
- url: http://, https://, www., or domain.tld patterns (com/ua/net/org/io)
- messenger: telegram/viber/whatsapp/signal keyword (whole word) followed by @username, a latin
  nickname, a number or a link; a separate @username. "Сигнал працює" is not a contact (10.32)
- email: name@domain.tld (8.5; before 8.5 it was caught only by chance via the url rule)

Mode is controlled by settings.ANTISPAM_MODE, read only by check_contacts() and contacts_blocked():
  'soft' -- flag listing, warn in message response (never hard block)
  'hard' -- raise ValidationError for listings, block message send
  'off'  -- detection disabled
"""

import re

from django.conf import settings

# Invisible characters people insert into a number to get past the filter.
_INVISIBLE_RE = re.compile('[\u00ad\u200b-\u200f\u2060\ufeff]')

_SEP = r'[\s.\-()]{0,3}'  # separators allowed between two digits
_PHONE_RE = re.compile(
    rf'(?<!\d)(?<!\d[.,])(?:3{_SEP}8{_SEP})?0{_SEP}[3-9](?:{_SEP}\d){{8}}(?!\d)'  # [38]0XXXXXXXXX, any grouping
    r'|'
    # +48..., 0048...; a code never starts with 0, so «1 000 000 000» is not taken for a number
    rf'(?:\+|(?<!\d)(?<!\d[ .,])00){_SEP}[1-9](?:{_SEP}\d){{8,14}}(?!\d)'
    r'|'
    # Neighbours without «+»: Poland, Germany, the Baltics, Moldova, Romania, Czechia, Slovakia
    r'(?<![\w.,])(?:(?:48|40|42[01])[ -]?\d{3}[ -]?\d{3}[ -]?\d{3}|49\d{10,11}|37[0-3]\d{8})(?!\w)',
)

_URL_RE = re.compile(
    r'(?:https?://|www\.)\S+'
    r'|'
    # A domain is looked for only from the start of a run of non-spaces: a run that matches from any later point
    # matches from its start too, and trying every point made the search quadratic.
    r'(?<!\S)\S+\.(?:com|ua|net|org|info|io|me|biz)\b',
    re.IGNORECASE,
)

# 8.5 (05-Q20): a keyword is matched as a whole word: «tg» inside a word and «ватсапп»/«телеграмний» do not
# trigger.
_MESSENGER_RE = re.compile(
    r'(?<!\w)(?:telegram|телеграм|tg|viber|вайбер|whatsapp|ватсап|signal|сигнал|вацап)(?!\w)'
    r'[\s:\-]+(?:@|https?:|[a-z][a-z0-9_]{3,}|\+?\d{6,})',
    re.IGNORECASE,
)
_NICK_RE = re.compile(r'(?<![\w.])@[a-z][a-z0-9_]{4,}', re.IGNORECASE)

# The lookbehind lets a match start only where the local part starts: without it every position of a long run is
# tried again and the search is quadratic (messaging.safety runs it over 50 messages on each read).
_EMAIL_RE = re.compile(r'(?<![\w.+\-])[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+', re.IGNORECASE)

# Type labels for error messages (Ukrainian interface).
CONTACT_LABELS = {'phone': 'телефон', 'email': 'email', 'url': 'посилання', 'messenger': 'месенджер'}


def contacts_error(found: list) -> str:
    kinds = ', '.join(CONTACT_LABELS.get(k, k) for k in found)
    return f'Текст містить контактні дані ({kinds}). Видаліть їх.'


_TME_RE = re.compile(r't\.me/\S+', re.IGNORECASE)

# In the order to cut them out of a text: an address holds a domain, a messenger holds a nickname.
CONTACT_PATTERNS = (_EMAIL_RE, _MESSENGER_RE, _TME_RE, _URL_RE, _NICK_RE, _PHONE_RE)


def visible(text: str) -> str:
    return _INVISIBLE_RE.sub('', text)


def detect_contacts(text: str) -> list:
    """Return list of detected contact type strings. Empty = clean."""
    if not text:
        return []
    text = visible(text)
    found = []
    if _PHONE_RE.search(text):
        found.append('phone')
    if _EMAIL_RE.search(text):
        found.append('email')
    # an email is not also counted as a link (the address domain looks like a url)
    if _URL_RE.search(_EMAIL_RE.sub(' ', text)):
        found.append('url')
    if _MESSENGER_RE.search(text) or _NICK_RE.search(text) or _TME_RE.search(text):
        found.append('messenger')
    return found


def contacts_blocked() -> bool:
    """True when a text with contacts must be refused, not just flagged."""
    return settings.ANTISPAM_MODE == 'hard'


def check_contacts(text: str) -> list:
    """detect_contacts() that respects the mode: always empty when detection is off."""
    return [] if settings.ANTISPAM_MODE == 'off' else detect_contacts(text)
