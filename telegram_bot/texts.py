"""Checking and rendering of the Telegram bot texts; the keys and defaults are in `text_registry.py`.

A text comes from `BotText` (edited in the admin, cached) or, when that fails, from the registry:
the bot does not fall over because of a missing or broken text.
"""
import logging
import re
import string
from html.parser import HTMLParser

from django.core.cache import cache

from .text_registry import HTML, PLAIN, REGISTRY, TextDef

logger = logging.getLogger(__name__)

BOT_PROFILE_LIMITS = {'bot_description': 512, 'bot_about': 120}  # Bot API: setMyDescription, setMyShortDescription
ALLOWED_TAGS = ('b', 'i', 'u', 's', 'a', 'code', 'pre')
CACHE_PREFIX = 'bottext:'
CACHE_TTL = 300  # safeguard for several processes; the main reset is the post_save/post_delete signals


# ─── Validation ───────────────────────────────────────────────────────────────

_HREF_RE = re.compile(r'^https://[^\s{}"<>]+$')
_LANG_RE = re.compile(r'^language-[A-Za-z0-9_+-]{1,32}$')
_ENTITIES = ('lt', 'gt', 'amp', 'quot')


class _TagChecker(HTMLParser):
    """Telegram HTML check: tags from the whitelist, paired, without bare `<`, `>`, `&`.

    Attributes: `a` only `href` with a literal https address (no placeholders: an address from user data is
    phishing),
    `pre`/`code` only `class="language-..."`. Comments, DOCTYPE,
    PI, CDATA and unsupported entities are forbidden.
    """

    def __init__(self):
        super().__init__(convert_charrefs=False)  # otherwise `&amp;` and a bare `&` are indistinguishable
        self.stack: list[str] = []
        self.errors: list[str] = []

    def _check_attrs(self, tag, attrs):
        for name, value in attrs:
            if tag == 'a' and name == 'href':
                if not value or not _HREF_RE.match(value):
                    self.errors.append('ссылка <a href> должна быть литеральным адресом https:// '
                                       '(без плейсхолдеров, javascript: и tg://)')
            elif tag in ('pre', 'code') and name == 'class':
                if not value or not _LANG_RE.match(value):
                    self.errors.append(f'у <{tag}> допустим только class="language-..."')
            else:
                self.errors.append(f'атрибут {name} у тега <{tag}> не разрешён')

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            self.errors.append(f'тег <{tag}> не разрешён (разрешены: {", ".join(ALLOWED_TAGS)})')
            return
        if tag == 'a' and 'a' in self.stack:
            self.errors.append('тег <a> нельзя вкладывать в <a>')
        self._check_attrs(tag, attrs)
        self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.errors.append(f'самозакрывающийся тег <{tag}/> не поддерживается')

    def handle_endtag(self, tag):
        if tag not in ALLOWED_TAGS:
            self.errors.append(f'тег </{tag}> не разрешён')
        elif not self.stack or self.stack[-1] != tag:
            self.errors.append(f'тег </{tag}> не имеет пары или закрыт не по порядку')
        else:
            self.stack.pop()

    def handle_data(self, data):
        if '<' in data or '>' in data or '&' in data:
            self.errors.append('символы <, > и & вне тегов нужно писать как &lt; &gt; &amp;')

    def handle_entityref(self, name):
        if name not in _ENTITIES:
            self.errors.append(f'сущность &{name}; не поддерживается (только &lt; &gt; &amp; &quot;)')

    def handle_charref(self, name):
        try:
            code = int(name[1:], 16) if name[:1] in ('x', 'X') else int(name)
        except ValueError:
            code = 0
        if code == 0 or 0xD800 <= code <= 0xDFFF or code > 0x10FFFF:
            self.errors.append(f'числовая сущность &#{name}; недопустима')

    def handle_comment(self, data):
        self.errors.append('HTML-комментарии не поддерживаются')

    def handle_decl(self, decl):
        self.errors.append('объявления <!...> не поддерживаются')

    def handle_pi(self, data):
        self.errors.append('инструкции <?...> не поддерживаются')

    def unknown_decl(self, data):
        self.errors.append('блоки <![...]> не поддерживаются')


def validate_text(key: str, text: str) -> list[str]:
    """List of understandable errors; an empty one - the text is allowed."""
    definition = REGISTRY.get(key)
    if definition is None:
        return [f'неизвестный ключ «{key}»']
    errors: list[str] = []

    try:
        parsed = list(string.Formatter().parse(text))
    except ValueError as exc:
        return [f'ошибка в фигурных скобках: {exc}. Литеральную скобку пишите как {{{{ или }}}}']
    for _literal, field, spec, conversion in parsed:
        if field is None:
            continue
        if field not in definition.placeholders:
            allowed = ', '.join('{%s}' % p for p in definition.placeholders) or 'нет'
            errors.append(f'плейсхолдер {{{field}}} не допускается (допустимые: {allowed})')
        elif spec or conversion:
            errors.append(f'в плейсхолдере {{{field}}} нельзя указывать формат или преобразование')

    if key.startswith('cmd_') and not 3 <= len(text) <= 256:
        errors.append('описание команды в меню Telegram: от 3 до 256 символов')
    if key.startswith('btn_') and len(text) > 64:
        errors.append('текст кнопки Telegram: не больше 64 символов')

    limit = BOT_PROFILE_LIMITS.get(key)
    if limit and len(text) > limit:
        errors.append(f'профиль бота в Telegram: не больше {limit} символов')

    if definition.kind == PLAIN:
        if '<' in text or '>' in text:
            errors.append('в этом тексте HTML-теги не поддерживаются: уберите < и >')
    else:
        checker = _TagChecker()
        checker.feed(text)
        checker.close()
        errors.extend(checker.errors)
        if checker.stack:
            errors.append('не закрыт тег: ' + ', '.join(f'<{t}>' for t in checker.stack))
    return list(dict.fromkeys(errors))


# ─── Getting text ────────────────────────────────────────────────────────────

def _stored(key: str) -> str | None:
    """Text from the cache or DB; None if the key is not in the DB (absence is not cached)."""
    cache_key = CACHE_PREFIX + key
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    from telegram_bot.models import BotText

    text = BotText.objects.filter(key=key).values_list('text', flat=True).first()
    if text is not None:
        cache.set(cache_key, text, CACHE_TTL)
    return text


def invalidate(key: str) -> None:
    cache.delete(CACHE_PREFIX + key)


def _render(template: str, definition: TextDef, ctx: dict) -> str:
    from telegram_bot.formatting import esc

    values = {k: (esc(v) if definition.kind == HTML else str(v)) for k, v in ctx.items()}
    return string.Formatter().vformat(template, (), values)


def get_text(key: str, **ctx) -> str:
    """Ready text by key. `ctx` values are escaped for html texts.

    No key in the DB, or the saved text does not render (old template, extra placeholder) ->
    default from the registry and a warning in the log; the bot does not crash.
    """
    definition = REGISTRY[key]  # unknown key - a programmer error
    template = None
    try:
        template = _stored(key)
    except Exception as exc:  # noqa: BLE001 - an unavailable DB/cache must not bring down the bot
        logger.warning('bottext %s: storage unavailable (%s), using default', key, type(exc).__name__)
    if template is None:
        logger.warning('bottext %s: not in DB, using default', key)
        template = definition.default
    try:
        return _render(template, definition, ctx)
    except (KeyError, IndexError, ValueError, AttributeError):
        logger.warning('bottext %s: text from DB does not fit the placeholders, using default', key)
        return _render(definition.default, definition, ctx)


async def aget_text(key: str, **ctx) -> str:
    """For async handlers: the DB/cache read runs in a thread."""
    from asgiref.sync import sync_to_async

    return await sync_to_async(get_text)(key, **ctx)
