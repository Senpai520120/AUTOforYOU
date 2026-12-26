"""9.46: the dealer's own ad, published elsewhere, fills the ordinary ad form.

Nothing is saved here. One page is read at the request of its owner, the answers go back to the form the dealer
checks and sends, so limits, moderation, antispam and VIN rules are those of any new ad. Three sources: a post of a
public Telegram channel, a page of the dealer's own site, and a text pasted by hand for everything else. Pages of
other marketplaces and of social networks are never asked: the first are not the dealer's, the second forbid it.

The address, the page and its text (a phone may be there) never get into logs or errors.
"""
import io
import json
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx
from django.conf import settings
from django.core import signing
from django.core.cache import cache
from rest_framework.exceptions import Throttled, ValidationError

from core.safe_download import DownloadRejected, body_chunks, make_client, open_checked
from core.uploads import ImageUploadError, max_bytes_from_setting, sanitize_image
from telegram_bot import ad_form, ad_text

from .dealer_feed import address_error
from .models import City, LocalListing

PAGE_SECONDS = 12
PHOTO_SECONDS = 15
PARSE_SECONDS = 3
PARSE_PART = 64 * 1024
PAGE_MAX_BYTES = 2 * 1024 * 1024
PHOTO_TOKEN_SECONDS = 3600
PHOTO_TOKEN_MAX = 3000
PHOTOS_READ_MAX = 200  # of a page: a hostile one names hundreds of thousands
# A download holds a worker of the site while somebody else's server is slow, so only a few go at the same time.
SLOTS_OF_USER, SLOTS_OF_SITE = 2, 4
SLOT_SECONDS = 60  # longer than any download: frees the slot of a worker that has died
_PHOTO_SALT = 'local_listings.link_import.photo'

TELEGRAM_HOSTS = {'t.me', 'telegram.me'}
TELEGRAM_POST = re.compile(r'/(?:s/)?(?P<channel>[A-Za-z][A-Za-z0-9_]{3,31})/(?P<post>[0-9]{1,10})/?')
# Business plan §4: ads are not taken from other marketplaces, even at the request of a seller.
MARKETPLACES = {
    'ria.com', 'olx.ua', 'rst.ua', 'automoto.ua', 'avtobazar.ua', 'besplatka.ua', 'autoscout24', 'mobile.de',
    'otomoto.pl', 'autoplius.lt', 'autogidas.lt', 'encar.com', 'cars.com', 'autotrader.com', 'copart.com', 'iaai.com',
    'bidfax.info',
}
SOCIAL = {'facebook.com', 'fb.com', 'instagram.com', 'instagr.am', 'threads.net', 'threads.com', 'tiktok.com'}

PASTE = 'Скопіюйте текст оголошення й вставте його в поле нижче, а фото додайте у формі.'
ADDRESS_FORMAT = 'Вкажіть повне посилання, що починається з https://.'
SOCIAL_REFUSED = f'Ця соцмережа не дозволяє сайтам читати дописи. {PASTE}'
MARKETPLACE_REFUSED = f'З інших майданчиків оголошення не переносимо. {PASTE}'
TELEGRAM_CLOSED = ('Потрібне посилання на допис публічного каналу, наприклад https://t.me/назва/123. '
                   f'Закриті канали й чати сайт не бачить. {PASTE}')
TELEGRAM_EMPTY = f'Такого допису немає або в ньому немає тексту. {PASTE}'
UNREACHABLE = f'Не вдалося відкрити сторінку. Перевірте посилання. {PASTE}'
NOT_A_PAGE = f'За посиланням не сторінка з оголошенням. {PASTE}'
NOT_AN_AD = f'Не знайшли на сторінці даних авто. {PASTE}'
TEXT_NOT_AN_AD = 'Не знайшли в тексті даних авто. Напишіть хоча б марку, модель, рік і ціну.'
BUSY = 'Зараз завантажується забагато оголошень. Спробуйте за хвилину.'
PHOTO_LOST = 'Фото не вдалося завантажити. Додайте його у формі.'

# The form has its own usual answer to these, so they are not named among what was not found.
_ANSWERED_BY_FORM = {'condition', 'price_type', ad_form.PHOTOS}


@dataclass
class Page:
    """What a page says about the car. ``texts``: from the most reliable to the least."""
    texts: list[str] = field(default_factory=list)
    description: str = ''
    photos: list[str] = field(default_factory=list)


# ─── Download ────────────────────────────────────────────────────────────────

def _of(host: str, domains: set[str]) -> bool:
    """The domain itself, its subdomains, and a name without a zone («autoscout24») in any zone."""
    labels = host.lower().rstrip('.').split('.')
    return any('.'.join(labels[i:]) in domains or labels[i] in domains for i in range(len(labels)))


def _host(url: str) -> str:
    """The name as it will be asked: «auto。ria。com» is «auto.ria.com» there. '' - not an address."""
    try:
        return httpx.URL(url).raw_host.decode('ascii').lower()
    except (httpx.InvalidURL, UnicodeError, ValueError):
        return ''


def _refusal(url: str) -> str:
    """Why this address is not asked ('' - it is). Also judges every redirect."""
    if address_error(url) or not (host := _host(url)):
        return ADDRESS_FORMAT
    if _of(host, SOCIAL):
        return SOCIAL_REFUSED
    return MARKETPLACE_REFUSED if _of(host, MARKETPLACES) else ''


class _Refused(Exception):
    """Not downloaded; the text is for the dealer."""


def _take_slot(name: str, slots: int) -> str:
    for number in range(slots):
        key = f'link_import:{name}:{number}'
        if cache.add(key, 1, timeout=SLOT_SECONDS):
            return key
    raise Throttled(detail=BUSY)


@contextmanager
def _slots(user):
    taken = []
    try:
        taken.append(_take_slot(f'user:{user.pk}', SLOTS_OF_USER))
        taken.append(_take_slot('site', SLOTS_OF_SITE))
        yield
    finally:
        cache.delete_many(taken)


def _download(url: str, *, seconds: int, max_bytes: int) -> tuple[bytes, httpx.Response]:
    deadline = time.monotonic() + seconds

    def allowed(link: str) -> bool:
        if error := _refusal(link):
            raise _Refused(error)
        return True

    try:
        with make_client() as client, open_checked(client, url, allowed, deadline=deadline) as response:
            response.raise_for_status()
            return b''.join(body_chunks(response, max_bytes=max_bytes, deadline=deadline)), response
    except (DownloadRejected, httpx.HTTPError, httpx.InvalidURL, ValueError):
        # One answer to all of them: it must not tell which names exist inside the network of the site.
        raise _Refused(UNREACHABLE) from None


def _page(url: str) -> tuple[str, str]:
    """(HTML, final address)"""
    try:
        body, response = _download(url, seconds=PAGE_SECONDS, max_bytes=PAGE_MAX_BYTES)
    except _Refused as error:
        raise _error(str(error)) from None
    if not response.headers.get('content-type', '').lower().startswith('text/html'):
        raise _error(NOT_A_PAGE)
    return _decode(body, response.charset_encoding or ''), str(response.url)


def _decode(body: bytes, charset: str) -> str:
    declared = re.search(rb'<meta[^>]{0,200}charset=["\']?([\w-]{1,40})', body[:2048], re.IGNORECASE)
    for name in (charset, declared[1].decode('ascii') if declared else '', 'utf-8'):
        try:
            return body.decode(name or 'utf-8')
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode('utf-8', errors='replace')


def _error(text: str, name: str = 'url') -> ValidationError:
    return ValidationError({name: [text]})


# ─── Reading HTML ────────────────────────────────────────────────────────────

_BLOCKS = {'p', 'div', 'li', 'tr', 'br', 'h1', 'h2', 'h3', 'h4', 'dt', 'section', 'ul', 'table'}
_SILENT = {'script', 'style', 'noscript', 'template', 'svg', 'nav', 'footer', 'header', 'aside', 'select', 'button'}
_CONTENT = {'main', 'article'}
_NODES_MAX = 500
_NUMBER_MAX = 10 ** 9


class _Reader(HTMLParser):
    """Meta tags, JSON-LD and the text and pictures of ``main``/``article``."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, list[str]] = {}
        self.heading, self.title, self.ld = [], [], []
        self.text: list[str] = []
        self.images: list[str] = []
        self._open: dict[str, int] = {}

    def _inside(self, names: set[str]) -> bool:
        return any(self._open.get(name) for name in names)

    def handle_starttag(self, tag, attrs):
        values = {name: value or '' for name, value in attrs}
        if tag == 'meta':
            name = (values.get('property') or values.get('name') or '').lower()
            self.meta.setdefault(name, []).append(values.get('content', '').strip())
        elif tag == 'img':
            source = values.get('data-src') or values.get('src', '')
            if self._inside(_CONTENT) and not self._inside(_SILENT):
                self.images.append(source)
        elif tag in _SILENT | _CONTENT | {'title', 'h1'}:
            self._open[tag] = self._open.get(tag, 0) + 1
            if tag == 'script' and values.get('type', '').strip().lower() == 'application/ld+json':
                self.ld.append('')
                self._open['ld'] = 1
        if tag in _BLOCKS:
            self.text.append('\n')

    def handle_endtag(self, tag):
        if self._open.get(tag):
            self._open[tag] -= 1
        if tag == 'script':
            self._open['ld'] = 0

    def handle_data(self, data):
        if self._open.get('ld'):
            self.ld[-1] += data
        elif self._open.get('title'):
            self.title.append(data)
        elif not self._inside(_SILENT - {'header'}):
            if self._open.get('h1'):
                self.heading.append(data)
            if self._inside(_CONTENT) and not self._open.get('header'):
                self.text.append(f'{data} ')


class _Post(HTMLParser):
    """The text and the photos of one Telegram post from its public widget."""
    _TEXT, _PHOTO = 'tgme_widget_message_text', 'tgme_widget_message_photo_wrap'

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text: list[str] = []
        self.photos: list[str] = []
        self._depth = 0  # of <div> inside the text

    def handle_starttag(self, tag, attrs):
        values = {name: value or '' for name, value in attrs}
        classes = values.get('class', '').split()
        if self._PHOTO in classes:
            self.photos += re.findall(r"background-image:\s*url\(['\"]?(https://[^'\")]{1,1000})", values.get('style', ''))
        if tag == 'div' and (self._depth or self._TEXT in classes):
            self._depth += 1
        if tag == 'br' and self._depth:
            self.text.append('\n')

    def handle_endtag(self, tag):
        if tag == 'div' and self._depth:
            self._depth -= 1

    def handle_data(self, data):
        if self._depth:
            self.text.append(data)


def _parse(reader, html: str):
    """In parts, so a page made to be slow is dropped half-read. No ``close()``: it rescans the rest at every open tag."""
    deadline = time.monotonic() + PARSE_SECONDS
    for start in range(0, len(html), PARSE_PART):
        try:
            reader.feed(html[start:start + PARSE_PART])
        except AssertionError:  # «<![ x»: html.parser gives up; what has been read is enough
            break
        if time.monotonic() > deadline:
            break
    return reader


# ─── A post of a channel ─────────────────────────────────────────────────────

def _telegram(url: str) -> Page:
    post = TELEGRAM_POST.fullmatch(urlsplit(url).path)
    if post is None:
        raise _error(TELEGRAM_CLOSED)
    html, _ = _page(f'https://t.me/{post["channel"]}/{post["post"]}?embed=1&mode=tme')
    found = _parse(_Post(), html)
    text = ''.join(found.text).strip()
    if not text:
        raise _error(TELEGRAM_EMPTY)
    return Page([text], text, found.photos)


# ─── A page of the dealer's site ─────────────────────────────────────────────

_CAR_TYPES = {'car', 'vehicle', 'product', 'individualproduct'}
# schema.org says it in English, the reader knows the words of a Ukrainian ad
_IN_WORDS = {
    'transmission': (('auto', 'автомат'), ('manual', 'механіка'), ('mechan', 'механіка')),
    'drive': (('frontwheel', 'передній привід'), ('rearwheel', 'задній привід'), ('allwheel', 'повний привід'),
              ('fourwheel', 'повний привід')),
}


def _ld_cars(blocks: list[str]) -> list[dict]:
    """The cars described for search engines, those named a car before an ordinary product."""
    waiting, cars, seen = [], [], 0
    for block in blocks:
        try:
            waiting.append(json.loads(block, strict=False))
        except (ValueError, RecursionError):
            continue
    while waiting and seen < _NODES_MAX:
        node, seen = waiting.pop(0), seen + 1
        if isinstance(node, list):
            waiting += node[:_NODES_MAX]
        elif isinstance(node, dict) and _types(node) & _CAR_TYPES:
            cars.append(node)
        elif isinstance(node, dict):
            waiting += [value for value in node.values() if isinstance(value, dict | list)]
    return sorted(cars, key=lambda car: _types(car) <= {'product', 'individualproduct'})


def _types(node: dict) -> set[str]:
    kinds = node.get('@type')
    return {str(kind).lower().rsplit('/', 1)[-1] for kind in (kinds if isinstance(kinds, list) else [kinds])}


def _said(value) -> str:
    """The words of a property: a string, a number, or an object with a name or a value."""
    if isinstance(value, list):
        value = value[0] if value else ''
    if isinstance(value, dict):
        value = value.get('name') or value.get('value') or ''
    return str(value).strip()[:300] if isinstance(value, str | int | float) and not isinstance(value, bool) else ''


def _translated(kind: str, value) -> str:
    said = _said(value).lower()
    return next((words for part, words in _IN_WORDS[kind] if part in said), said)


def _whole(value) -> str:
    try:
        number = Decimal(_said(value))
        return f'{number:.0f}' if 0 < number < _NUMBER_MAX else ''  # «1e999999» would be a megabyte of zeros
    except InvalidOperation:
        return ''


def _ld_text(car: dict) -> str:
    """The facts of the car written as an ad, so there is one reader of all sources."""
    offer = car.get('offers')
    offer = offer[0] if isinstance(offer, list) and offer else offer
    offer = offer if isinstance(offer, dict) else {}
    run = car.get('mileageFromOdometer')
    miles = isinstance(run, dict) and str(run.get('unitCode') or run.get('unitText') or '').upper() in ('SMI', 'MI')
    name, brand, model = _said(car.get('name')), _said(car.get('brand')), _said(car.get('model'))
    year = next(filter(None, (_said(car.get(key))[:4] for key in (
        'vehicleModelDate', 'modelDate', 'productionDate', 'releaseDate'))), '')
    price, mileage = _whole(offer.get('price')), _whole(run)
    vin = _said(car.get('vehicleIdentificationNumber'))
    lines = [
        ' '.join(filter(None, (brand, model))) or name,
        f'{year} рік' if year else '',
        f'пробіг {mileage} {"миль" if miles else "км"}' if mileage else '',
        f'ціна {price} {_said(offer.get("priceCurrency"))}' if price else '',
        _said(car.get('fuelType')), _translated('transmission', car.get('vehicleTransmission')),
        _said(car.get('bodyType')), _translated('drive', car.get('driveWheelConfiguration')), _said(car.get('color')),
        f'vin {vin}' if vin else '',
        name,
    ]
    return '\n'.join(filter(None, lines))


def _plain(html) -> str:
    text = re.sub(r'<br\s{0,9}/?>|</p>', '\n', html if isinstance(html, str) else '', flags=re.IGNORECASE)
    return unescape(re.sub(r'<[^<>]{0,500}>', ' ', text)).strip()


def _ld_images(car: dict) -> list[str]:
    images = car.get('image')
    return [str(image.get('url') or image.get('contentUrl') or '') if isinstance(image, dict) else str(image)
            for image in (images if isinstance(images, list) else [images]) if image]


def _site(url: str) -> Page:
    html, final = _page(url)
    found = _parse(_Reader(), html)
    cars = _ld_cars(found.ld)
    car = cars[0] if cars else {}
    meta = {name: next(filter(None, values), '') for name, values in found.meta.items()}
    heading = ''.join(found.heading).strip() or meta.get('og:title') or ''.join(found.title).strip()
    description = _plain(car.get('description')) or meta.get('og:description') or meta.get('description', '')
    photos = _ld_images(car) + found.meta.get('og:image', [])
    if len(set(photos)) < 2:  # the one picture for social networks: the gallery is on the page itself
        photos += found.images
    texts = [_ld_text(car), f'{heading}\n{description}', ''.join(found.text)]
    links = (_joined(final, photo) for photo in photos[:PHOTOS_READ_MAX])
    return Page(texts, description, [link for link in links if link])


def _joined(page: str, link: str) -> str:
    try:
        return urljoin(page, link) if link else ''
    except ValueError:  # «http://[»
        return ''


# ─── Answers for the form ────────────────────────────────────────────────────

def _read(page: Page) -> tuple[dict, bool]:
    """(answers of the form, whether a phone or a link was left out). A less reliable text only adds what is missing."""
    data = {}
    for text in filter(str.strip, page.texts):
        found = ad_text.read(text, data)
        other_car = data.get('make_id') and found.data.get('make_id', data['make_id']) != data['make_id']
        for name, value in found.data.items():
            if name == 'description' or other_car and name in ('make_id', 'model_id', 'vin'):
                continue
            if name == 'currency' and 'price' in data and data['price'] != found.data.get('price'):
                continue  # of another sum
            data.setdefault(name, value)
    if not data or not page.description.strip():
        return data, False
    told = ad_text.read(page.description, data)
    return {**data, 'description': told.data.get('description', '')}, told.contacts


def _complete(data: dict) -> dict:
    """What follows from the answers, and the names the form shows next to the ids."""
    if 'body_type' not in data and (body := ad_form.only_body(data.get('model_id'))):
        data['body_type'] = body
    if data.get('mileage_km'):
        data.setdefault('condition', LocalListing.Condition.USED.value)
    data |= {'make': ad_form.shown(ad_form.STEP_BY_FIELD['make_id'], data) if 'make_id' in data else '',
             'model': ad_form.shown(ad_form.STEP_BY_FIELD['model_id'], data) if 'model_id' in data else ''}
    city = City.objects.filter(pk=data.get('city')).select_related('region').first()
    if city:
        data |= {'city_name': city.name, 'region': city.region_id, 'region_name': city.region.name}
    return data


def _missing(data: dict) -> list[str]:
    """Labels of the required answers nobody has found."""
    return [ad_form.label(step) for step in ad_form.asked_steps(data)
            if step.field not in data and step.field not in _ANSWERED_BY_FORM and not step.optional(data)]


def _from_link(url: str) -> Page:
    url = re.sub(r'^http://', 'https://', url.strip(), flags=re.IGNORECASE)
    if '://' not in url:
        url = f'https://{url}'  # as people copy it: «t.me/cars/12»
    if error := _refusal(url):
        raise _error(error)
    return _telegram(url) if _host(url) in TELEGRAM_HOSTS else _site(url)


def read_ad(user, *, url: str = '', text: str = '') -> dict:
    """The answers for the form. ``ValidationError`` when there is nothing to fill it with."""
    if url:
        with _slots(user):
            page = _from_link(url)
    else:
        page = Page([text], text)
    data, contacts = _read(page)
    if not data.keys() - {'description'}:
        raise _error(NOT_AN_AD) if url else _error(TEXT_NOT_AN_AD, 'text')
    links = [link for link in dict.fromkeys(page.photos) if not _refusal(link)]
    tokens = [token for link in links if len(token := _photo_token(user, link)) <= PHOTO_TOKEN_MAX]
    return {
        'answers': _complete(data), 'missing': _missing(data), 'contacts_removed': contacts,
        'photos': tokens[:settings.LOCAL_LISTING_MAX_PHOTOS],
    }


# ─── Photos ──────────────────────────────────────────────────────────────────

def _photo_token(user, url: str) -> str:
    """Signed, so the site downloads only pictures it has found itself, for the one who asked."""
    return signing.dumps([user.pk, url], salt=_PHOTO_SALT)


def photo(user, token: str) -> bytes:
    """The picture as a clean JPEG for the form, which uploads it like any chosen file."""
    try:
        owner, url = signing.loads(token, salt=_PHOTO_SALT, max_age=PHOTO_TOKEN_SECONDS)
    except signing.BadSignature:
        raise ValidationError({'detail': PHOTO_LOST}) from None
    if owner != user.pk:
        raise ValidationError({'detail': PHOTO_LOST})
    max_bytes = max_bytes_from_setting('LOCAL_LISTING_PHOTO_MAX_SIZE_MB')
    try:
        with _slots(user):
            body, _ = _download(url, seconds=PHOTO_SECONDS, max_bytes=max_bytes)
            clean = sanitize_image(io.BytesIO(body), max_bytes=max_bytes, as_jpeg=True,
                                   max_side=int(settings.LOCAL_LISTING_PHOTO_MAX_SIDE))
    except (_Refused, ImageUploadError):
        raise ValidationError({'detail': PHOTO_LOST}) from None
    return clean.read()
