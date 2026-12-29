"""9.6: signs of fraud in a chat message, to warn whoever reads it.

Advice only: the text is never changed, hidden or blocked, unlike local_listings.antispam.
"""
import re
import unicodedata
from urllib.parse import urlsplit

from core.links import site_url
from local_listings.antispam import _EMAIL_RE, _INVISIBLE_RE, _MESSENGER_RE, detect_contacts

PREPAYMENT, CARD_REQUEST, CARD = 'prepayment', 'card_request', 'card'
MESSENGER, LINK = 'messenger', 'link'
WARNING_KINDS = (PREPAYMENT, CARD_REQUEST, CARD, MESSENGER, LINK)

# 16 digits as printed on a card, or written together.
_CARD_RE = re.compile(r'(?<!\d)\d{4}(?:[ \-.]?\d{4}){3}(?!\d)')
_MESSENGER_LINK_RE = re.compile(
    r'(?<![\w.\-])(?:t\.me|telegram\.me|wa\.me|(?:chat|api)\.whatsapp\.com|invite\.viber\.com|signal\.me)/\S*'
    r'|(?:viber|tg|whatsapp)://\S*',
    re.IGNORECASE,
)
# With a scheme or `www.` any host is a link; a bare one only with a domain that scam pages use.
_URL_LINK_RE = re.compile(r'(?:https?://|(?<![\w@.\-])www\.)[^\s<>"]+', re.IGNORECASE)
_DOMAIN_RE = re.compile(
    r'(?<![\w@.\-])(?:[\w\-]+\.)+'
    r'(?:com|ua|net|org|info|io|me|biz|xyz|top|site|online|shop|link|click|live|app|store|pro|cc|ru)'
    r'(?![\w\-])(?:/[^\s<>"]*)?',
    re.IGNORECASE,
)


# Stricter than the patterns above: any name with a top-level domain, short links included. Cyrillic endings
# are
# listed, so that «м.Київ» is not taken for an address. The lookbehind starts a match only at the start of a
# word.
_ANY_DOMAIN_RE = re.compile(
    r'(?<![\w\-])[\w\-]+\.(?:[a-z]{2,}|xn--[a-z0-9\-]+|укр|рф|бел|рус|ком|онлайн|сайт)(?!\w)')
_IP_RE = re.compile(r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])')
_SCHEME_RE = re.compile(r'\w://')
_ANY_NICK_RE = re.compile(r'(?<![\w.])@\w{3,}')


def _passes_luhn(digits: str) -> bool:
    """Checksum of every bank card; keeps order and tracking numbers from raising the warning."""
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char) * (2 if position % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def _is_own_link(link: str) -> bool:
    link = link.replace('\\', '/')  # browsers read `evil.top\@our.site` as evil.top, urlsplit does not
    try:
        host = urlsplit(link if '://' in link else f'//{link}').hostname or ''
    except ValueError:
        return False  # broken address: not ours
    own = urlsplit(site_url()).hostname or ''
    return host.removeprefix('www.') == own.removeprefix('www.')


def _normalize(text: str) -> str:
    return ' '.join(_INVISIBLE_RE.sub('', text).casefold().replace('’', "'").split())


def _links(plain: str) -> list[str]:
    """Addresses outside messenger links: first with a scheme or `www.`, then bare domains.

    Emails are cut out only for the second pass: before the first one they would take the userinfo of
    `https://our.site@evil.top` away together with the host the link really leads to.
    """
    text = _MESSENGER_LINK_RE.sub(' ', plain)
    bare = _EMAIL_RE.sub(' ', _URL_LINK_RE.sub(' ', text))
    return _URL_LINK_RE.findall(text) + _DOMAIN_RE.findall(bare)


def parse_phrases(raw: str) -> list[str]:
    """One phrase per line, as the admin field stores them."""
    return [phrase for phrase in map(_normalize, raw.splitlines()) if phrase]


def _mentions(plain: str, phrases: list[str]) -> bool:
    # A phrase matches from the start of a word, so one stem covers the endings.
    return any(re.search(rf'(?<!\w){re.escape(phrase)}', plain) for phrase in phrases)


def has_contact_or_address(text: str) -> bool:
    """9.71: any address or contact, for the first messages to a stranger. Ignores ANTISPAM_MODE."""
    plain = _normalize(unicodedata.normalize('NFKC', text).replace('\u3002', '.'))
    return bool(
        detect_contacts(plain) or _ANY_DOMAIN_RE.search(plain) or _IP_RE.search(plain)
        or _MESSENGER_LINK_RE.search(plain) or _SCHEME_RE.search(plain) or _ANY_NICK_RE.search(plain))


def message_warnings(text: str, prepayment_phrases: list[str], card_request_phrases: list[str]) -> list[str]:
    """Kinds of warnings for `text`, in the order of WARNING_KINDS. The phrases come from parse_phrases()."""
    plain = _normalize(text)
    found = []
    if _mentions(plain, prepayment_phrases):
        found.append(PREPAYMENT)
    if _mentions(plain, card_request_phrases):
        found.append(CARD_REQUEST)
    if any(_passes_luhn(re.sub(r'\D', '', match)) for match in _CARD_RE.findall(plain)):
        found.append(CARD)
    if _MESSENGER_LINK_RE.search(plain) or _MESSENGER_RE.search(plain):
        found.append(MESSENGER)
    if any(not _is_own_link(link) for link in _links(plain)):
        found.append(LINK)
    return found
