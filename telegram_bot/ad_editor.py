"""The ad form in the bot: questions, photos, preview, sending. Every function is one step of ``run_step``."""
import logging
import re
import time

from django.conf import settings
from rest_framework.exceptions import ValidationError

from core.uploads import allowed_formats, max_bytes_from_setting
from local_listings.models import LocalListing
from local_listings.moderation_notify import listing_title
from local_listings.services import min_photos, not_enough_photos_text
from local_listings.submission import check_can_submit, check_photo_limit, check_photo_rate
from telegram_bot import ad_form, ad_text
from telegram_bot.ad_dialog import (
    DRAFT_DAYS,
    FormButton,
    Screen,
    State,
    Stop,
    button,
    created_listing,
    error_text,
    form,
    in_pairs,
    link_rows,
    locked_state,
    mine,
    new_token,
)
from telegram_bot.ad_form import PHOTOS, PREVIEW, STEP_BY_FIELD
from telegram_bot.formatting import esc
from telegram_bot.texts import get_text
from vehicles.bodies import is_unusual_body

logger = logging.getLogger(__name__)

SENDING_SECONDS = 900          # longer than all retries of the task: after that the draft is open again
PREVIEW_VALUE_MAX = 1000       # a Telegram message holds 4096 characters
QUERY_MAX = 100
ALBUM_MAX = 10                 # Telegram splits a longer set of photos into albums of ten
QUEUE_MAX = 10                 # cars waiting behind the current one
# Questions whose answer is free text: an ad written there is that answer, not a set of facts.
OWN_TEXT = {'description', 'vin', 'auction_history_url'}
LONE_LINK = re.compile(r'\s*(?:https?://|t\.me/)\S+\s*', re.IGNORECASE)
BARE_NUMBER = re.compile(r'\s*\d[\d\s.,]*')


def new_draft() -> dict:
    """``data``: field -> answer; ``photos``: Telegram file ids; ``sending``: token of the running task.

    ``quick``: written in one message, only what is missing is asked; ``group``: the album it came with;
    ``order``: file id -> [message id, album], as the photos of an album arrive in any order.
    """
    return {'data': {}, 'photos': [], 'field': ad_form.STEPS[0].field, 'consents': [], 'album': '',
            'sending': '', 'sending_until': 0, 'quick': False, 'group': '', 'order': {}}


def _draft(state: State) -> dict:
    state.edit = None
    if state.draft is None:
        raise Stop(Screen(get_text('ad_no_draft'), [[form('btn_ad_new', 'new')]]))
    if state.draft['sending']:
        if time.time() < state.draft['sending_until']:
            raise Stop(Screen(get_text('ad_sending')))
        # The worker died after creating the ad: a draft opened again would send a second one.
        listing = created_listing(state.draft['sending'])
        if listing is not None:
            state.draft = None
            raise Stop(Screen(esc(get_text('ad_sent', title=listing_title(listing)))))
        state.draft['sending'] = ''
    return state.draft


# ─── Screens ─────────────────────────────────────────────────────────────────

def _current(draft: dict, note: str = '') -> Screen:
    if draft['field'] == PREVIEW:
        return _preview(draft, note)
    return _question(draft, note)


def _question(draft: dict, note: str = '', found=()) -> Screen:
    data, step = draft['data'], STEP_BY_FIELD[draft['field']]
    steps = ad_form.asked_steps(data)
    context = {'ad_ask_photos': {'min': min_photos(), 'max': settings.LOCAL_LISTING_MAX_PHOTOS},
               'ad_ask_number': {'label': ad_form.label(step)},
               'ad_ask_choice': {'label': ad_form.label(step)}}.get(step.ask, {})
    lines = [note, _progress(draft, step, steps), get_text(step.ask, **context)]
    # No count under «photo added»: the rest of the album is still on its way.
    if draft['photos'] and not note if step.field == PHOTOS else step.field in data:
        lines.append(get_text('ad_current', value=_shown(step, draft)))

    options = found or ad_form.options(step, data)
    rows = in_pairs([button(text, FormButton(action='set', field=step.field, value=value)) for value, text in options])
    if step.field == PHOTOS:
        rows.append([form('btn_ad_photos_done', 'photos', value='done')])
        if draft['photos']:
            rows.append([form('btn_ad_photo_undo', 'photos', value='undo'),
                         form('btn_ad_photos_clear', 'photos', value='clear')])
    if step.optional(data):
        rows.append([form('btn_ad_skip', 'skip', step.field)])
    navigation = [] if step is steps[0] else [form('btn_ad_back', 'back', step.field)]
    if ad_form.next_field(data) == PREVIEW:
        navigation.append(form('btn_ad_review', 'next'))
    elif ad_form.answered(step, data):
        navigation.append(form('btn_ad_resume', 'next'))
    return Screen('\n\n'.join(filter(None, lines)), [*rows, navigation, [form('btn_ad_cancel', 'cancel')]],
                  home=False)


def _progress(draft: dict, step, steps: list) -> str:
    if not draft.get('quick'):
        return get_text('ad_progress', step=steps.index(step) + 1, total=len(steps))
    left = [ad_form.label(other) for other in steps if not ad_form.answered(other, draft['data'])]
    return get_text('ad_quick_left', fields=', '.join(left)) if left else ''


def _shown(step, draft: dict) -> str:
    value = ad_form.shown(step, draft['data'], draft['photos'])
    return value if len(value) <= PREVIEW_VALUE_MAX else value[:PREVIEW_VALUE_MAX] + '…'


def _preview(draft: dict, note: str = '') -> Screen:
    fields = '\n'.join(get_text('ad_line', label=ad_form.label(step), value=_shown(step, draft))
                       for step in ad_form.asked_steps(draft['data']))
    lines = [note, get_text('ad_preview'), fields, esc(settings.LOCAL_LISTING_SALE_NOTICE)]
    consents = [
        [button(f'{"☑" if name in draft["consents"] else "☐"} {get_text(key)}', FormButton(action='agree', field=name))]
        for name, key in ad_form.CONSENTS.items()
    ]
    return Screen('\n\n'.join(filter(None, lines)), [
        *consents, *link_rows('btn_ad_rules', '/rules'), [form('btn_ad_send', 'send')],
        [form('btn_ad_change', 'change'), form('btn_ad_cancel', 'cancel')],
    ], home=False)


# ─── Start and end of a draft ────────────────────────────────────────────────

def start(user, state: State) -> Screen:
    state.edit = None
    if state.draft is not None:
        _draft(state)
        if state.draft.pop('waited', False):  # a car from the queue has not been shown yet
            return _current(state.draft)
        return Screen(get_text('ad_has_draft'), [[form('btn_ad_resume', 'resume'), form('btn_ad_restart', 'restart')]])
    return restart(user, state)


def restart(user, state: State) -> Screen:
    if state.draft is not None:
        _draft(state)  # not while it is being sent
    check_can_submit(user)
    state.draft = new_draft()
    return _question(state.draft, get_text('ad_intro', days=DRAFT_DAYS))


def resume(user, state: State) -> Screen:
    return _current(_draft(state))


def ask_cancel(user, state: State) -> Screen:
    _draft(state)
    return Screen(get_text('ad_cancel_ask'), [[form('btn_ad_drop', 'drop'), form('btn_ad_resume', 'resume')]],
                  home=False)


def drop(user, state: State) -> Screen:
    _draft(state)
    state.draft = None
    lines = [get_text('ad_cancelled'), get_text('ad_next') if state.queue else '']
    return Screen('\n\n'.join(filter(None, lines)), [[form('btn_ad_new', 'new'), mine('btn_ad_mine', 'list')]])


# ─── Answers ─────────────────────────────────────────────────────────────────

def _save_answer(draft: dict, name: str, value) -> Screen:
    data = draft['data']
    dependent = ad_form.DEPENDENT.get(name)
    if dependent and data.get(name) != value:
        data.pop(dependent, None)
    if data.get(name) != value:
        draft['consents'] = []  # they were given for the data as it was
    data[name] = value
    draft['field'] = ad_form.next_field(data)
    return _current(draft)


def _read(draft: dict, raw) -> Screen:
    step = STEP_BY_FIELD[draft['field']]
    try:
        value = ad_form.read_answer(step, raw)
    except ValidationError as exc:
        return _question(draft, esc(error_text(exc)))
    return _save_answer(draft, step.field, value)


def link_hint() -> str:
    """9.46: a link brings neither the text nor the photos here, the forwarded post itself does."""
    return get_text('ad_link_hint')


def about_link(user, state: State) -> Screen:
    return Screen(link_hint(), [[form('btn_ad_new', 'new')]])


def answer_text(user, state: State, text: str) -> Screen:
    if state.draft is not None and state.draft['field'] not in OWN_TEXT and LONE_LINK.fullmatch(text):
        return _current(_draft(state), link_hint())
    quick = _quick_text(user, state, text)
    if quick is not None:
        return quick
    draft = _draft(state)
    if draft['field'] == PREVIEW:
        return _preview(draft, get_text('ad_use_buttons'))
    step = STEP_BY_FIELD[draft['field']]
    if not ad_form.typed(step):
        return _question(draft, get_text('ad_use_buttons'))
    if step.search is None:
        return _read(draft, text)
    found = step.search(text, draft['data'])
    if found.exact is not None:
        return _read(draft, found.exact)
    if found.options:
        return _question(draft, get_text('ad_pick'), found.options)
    return _question(draft, get_text('ad_not_found', query=text[:QUERY_MAX]))


def _asked_now(draft: dict, name: str) -> None:
    """A button of an old message must not answer another question."""
    if draft['field'] != name:
        raise Stop(_current(draft))


def choose(user, state: State, name: str, value: str) -> Screen:
    draft = _draft(state)
    _asked_now(draft, name)
    if name in (PREVIEW, PHOTOS):
        raise Stop(_current(draft))
    if name == 'body_type' and is_unusual_body(draft['data'].get('model_id'), value):
        return _ask_unusual_body(draft, value)
    return _read(draft, value)


def _ask_unusual_body(draft: dict, value: str) -> Screen:
    data = draft['data']
    car = ' '.join(ad_form.shown(STEP_BY_FIELD[name], data) for name in ('make_id', 'model_id'))
    body = dict(ad_form.options(STEP_BY_FIELD['body_type'], data)).get(value)
    if body is None:  # not a body at all: the usual error of the form
        return _read(draft, value)
    return Screen(get_text('ad_body_unusual', car=car, body=body), [
        [form('btn_ad_body_change', 'change', 'body_type')],
        [button(get_text('btn_ad_body_sure', body=body), FormButton(action='sure', field='body_type', value=value))],
    ], home=False)


def choose_anyway(user, state: State, name: str, value: str) -> Screen:
    """The seller confirmed an unusual body."""
    draft = _draft(state)
    _asked_now(draft, 'body_type')
    return _read(draft, value)


def skip(user, state: State, name: str) -> Screen:
    draft = _draft(state)
    _asked_now(draft, name)
    if name == PREVIEW or not STEP_BY_FIELD[name].optional(draft['data']):
        raise Stop(_current(draft))
    return _save_answer(draft, name, None)


def go_back(user, state: State, name: str) -> Screen:
    draft = _draft(state)
    _asked_now(draft, name)
    if name != PREVIEW:
        draft['field'] = ad_form.previous_field(name, draft['data'])
    return _current(draft)


def go_next(user, state: State) -> Screen:
    draft = _draft(state)
    draft['field'] = ad_form.next_field(draft['data'])
    return _current(draft)


def change(user, state: State, name: str) -> Screen:
    """Without a field - the list of fields; with one - its question."""
    draft = _draft(state)
    steps = ad_form.asked_steps(draft['data'])
    if name in [step.field for step in steps]:
        draft['field'] = name
        return _question(draft)
    fields = [button(ad_form.label(step), FormButton(action='change', field=step.field)) for step in steps]
    return Screen(get_text('ad_what_change'), [*in_pairs(fields), [form('btn_ad_review', 'next')]], home=False)


# ─── Photos ──────────────────────────────────────────────────────────────────

def add_photo(user, state: State, file_id: str, size: int, mime: str, album: str,
              message_id: int = 0, caption: str = '') -> Screen | None:
    """None: another photo of an album that already has its answer."""
    draft = _photo_draft(user, state, album, bool(caption))
    note = _photo_refusal(draft, size, mime)
    if not note:
        _keep_photo(draft, file_id, message_id, album)
    found = ad_text.read(caption) if caption else ad_text.Read()
    if found.is_ad:
        if draft['data'] or _has_other_album(draft, album):
            draft = _part_with_album(user, state, draft, album, file_id)
        draft['group'] = album
        _fill(user, draft, found)
        if album and not note and draft is state.draft:
            return None  # the card is shown when the album has arrived: album_card()
        return _answer_about(state, draft, note or _read_note(found))
    draft['data'].pop(PHOTOS, None)  # «Готово» checks the new set again
    own = bool(album) and draft.get('group') == album
    if own or draft['field'] != PHOTOS:
        _settle(draft)
    if own and draft.get('quick') and not note:
        return None
    # One answer per outcome of an album: its photos come as separate messages.
    note = note or get_text('ad_photo_added' if draft['field'] == PHOTOS else 'ad_quick_photos')
    answer = [album, note]
    if album and draft['album'] == answer:
        return None
    draft['album'] = answer
    return _answer_about(state, draft, note)


def album_card(user, state: State, album: str) -> Screen | None:
    """The ad that came with this album; None when the album has been answered already."""
    if state.draft is None or not state.draft.get('quick') or state.draft.get('group') != album:
        return None
    return _current(_draft(state), get_text('ad_quick_read'))


def _answer_about(state: State, draft: dict, note: str) -> Screen:
    if draft is state.draft:
        return _current(draft, note)
    lines = [get_text('ad_queued', count=len(state.queue)), '' if draft['quick'] else note]
    return Screen('\n\n'.join(filter(None, lines)), [[form('btn_ad_resume', 'resume')]], home=False)


def _busy(state: State) -> bool:
    """The current ad is filled or on its way: what comes next is about another car."""
    try:
        return _draft(state)['field'] == PREVIEW
    except Stop:  # being sent, or found sent already: then there is no draft any more
        return state.draft is not None


def _photo_draft(user, state: State, album: str, captioned: bool) -> dict:
    state.edit = None
    if album:
        for draft in filter(None, [state.draft, *state.queue]):
            if draft.get('group') == album or _album_photos(draft, album):
                return _draft(state) if draft is state.draft else draft  # not into an ad that is being sent
    busy = state.draft is not None and _busy(state)  # may find the ad sent: then there is no draft any more
    if state.draft is not None and (_continues(state.draft, album, captioned)
                                    or not busy and not _has_its_album(state.draft, album, captioned)):
        return state.draft
    if state.draft is not None and not album and not captioned:  # a single photo starts no second car
        _draft(state)  # «being sent», when it is
        raise Stop(_preview(state.draft, get_text('ad_use_buttons')))
    return _next_draft(user, state, album)


def _album_photos(draft: dict, album: str) -> list[str]:
    return [photo for photo in draft['photos'] if draft.get('order', {}).get(photo, [0, ''])[1] == album]


def _continues(draft: dict, album: str, captioned: bool) -> bool:
    """The rest of more than ten photos of one car: a full album came right before, and nothing is said about another car."""
    group = draft.get('group')
    return bool(album and group) and not captioned and not draft['sending'] and len(_album_photos(draft, group)) == ALBUM_MAX


def _has_its_album(draft: dict, album: str, captioned: bool) -> bool:
    """A car read from a message has its photos: another album without a text is about another car."""
    return (bool(album) and not captioned and draft.get('quick', False) and draft['field'] != PHOTOS
            and any(source for _, source in draft.get('order', {}).values()))


def _has_other_album(draft: dict, album: str) -> bool:
    """Photos of another car wait for their text here. A full album is the beginning of this one."""
    others = {source for _, source in draft.get('order', {}).values()} - {album, ''}
    return bool(album) and any(len(_album_photos(draft, other)) < ALBUM_MAX for other in others)


def _move_photo(photo: str, source: dict, target: dict) -> None:
    source['photos'].remove(photo)
    _keep_photo(target, photo, *source['order'].pop(photo))
    source['data'].pop(PHOTOS, None)
    _settle(source)


def _next_draft(user, state: State, album: str = '') -> dict:
    """An empty draft: the current one, or behind it when there is one already."""
    if len(state.queue) >= QUEUE_MAX:
        raise Stop(Screen(get_text('ad_queue_full', count=QUEUE_MAX), [[form('btn_ad_resume', 'resume')]]))
    check_can_submit(user)
    draft = {**new_draft(), 'group': album}
    if state.draft is None:
        state.draft = draft
    else:
        draft['waited'] = True
        state.queue.append(draft)
    return draft


def _part_with_album(user, state: State, draft: dict, album: str, file_id: str) -> dict:
    """The caption names another car than the draft: its photos go with it."""
    other = _next_draft(user, state, album)
    for photo in _album_photos(draft, album) if album else [file_id]:
        if photo in draft['photos']:
            _move_photo(photo, draft, other)
    return other


def _keep_photo(draft: dict, file_id: str, message_id: int, album: str) -> None:
    order = draft.setdefault('order', {})
    if file_id in draft['photos']:
        return
    order[file_id] = [message_id, album]
    draft['photos'].append(file_id)
    draft['photos'].sort(key=lambda photo: order.get(photo, [0])[0])  # the first one becomes the main photo


# ─── The whole ad in one message ─────────────────────────────────────────────

def _quick_text(user, state: State, text: str) -> Screen | None:
    """The answer to a message that describes the car; None when it answers the question on the screen."""
    draft = state.draft
    if draft is None or draft['field'] in OWN_TEXT or _answers_the_question(draft, text):
        return None
    found = ad_text.read(text, draft['data'])
    waiting = next((other for other in state.queue if not other['data']), None)
    settled = draft.get('quick') or _busy(state)  # not in the middle of the questions
    # Facts without a make may be the answers to the questions of this car, not the text of the waiting one.
    for_waiting = waiting and (draft['field'] == PREVIEW or 'make_id' in found.data)
    if state.draft is not None and draft['data'] and settled and found.is_ad and (for_waiting or _another_car(draft, found)):
        draft = waiting or _next_draft(user, state)
        _fill(user, draft, found)
        return _answer_about(state, draft, _read_note(found))
    draft = _draft(state)
    if not draft['data']:
        if not found.is_ad and 'model_id' not in found.data:
            return None
        _fill(user, draft, found)
    elif draft['field'] == PREVIEW or draft.get('quick'):
        if not found.facts:
            return None
        _correct(draft, found)
    else:
        return None
    return _current(draft, _read_note(found))


def _answers_the_question(draft: dict, text: str) -> bool:
    """«2000» under the question about the price is the price, not a year."""
    step = STEP_BY_FIELD.get(draft['field'])  # none for the card
    return step is not None and ad_form.typed(step) and BARE_NUMBER.fullmatch(text) is not None


def _another_car(draft: dict, found: ad_text.Read) -> bool:
    """A whole ad with another make, model, year or VIN. «2016 рік» alone is a correction: see Read.is_ad."""
    known = draft['data']
    return any(known.get(name) and found.data.get(name) and known[name] != found.data[name]
               for name in ('make_id', 'model_id', 'year', 'vin'))


def _read_note(found: ad_text.Read) -> str:
    lines = [get_text('ad_quick_read'), get_text('ad_quick_contacts') if found.contacts else '']
    return '\n'.join(filter(None, lines))


def _fill(user, draft: dict, found: ad_text.Read) -> None:
    """Facts of the message, then what follows from them. All of it is on the card the seller confirms."""
    data = draft['data']
    data.update(found.data)
    draft['quick'] = True
    if 'body_type' not in data and (body := ad_form.only_body(data.get('model_id'))):
        data['body_type'] = body
    if data.get('mileage_km'):
        data.setdefault('condition', LocalListing.Condition.USED.value)
    data.setdefault('price_type', LocalListing.PriceType.FIXED.value)
    if 'city' not in data:
        last = LocalListing.objects.filter(owner=user, city__is_active=True).order_by('-pk').values_list('city', flat=True)
        if last:
            data['city'] = last[0]
    _settle(draft)


def _correct(draft: dict, found: ad_text.Read) -> None:
    """«ціна 12000» under the card, or several missing answers at once. The description is changed by its
button."""
    data = draft['data']
    if 'make_id' in found.data and found.data['make_id'] != data.get('make_id'):
        data.pop('model_id', None)
    if any(data.get(name) != found.data[name] for name in found.facts):
        draft['consents'] = []  # they were given for the data as it was
    data.update({name: found.data[name] for name in found.facts})
    _settle(draft)


def _settle(draft: dict) -> None:
    """A quick draft asks for nothing that may be left out."""
    data = draft['data']
    if draft.get('quick'):
        for step in ad_form.STEPS:
            if step.asked(data) and step.optional(data):
                data.setdefault(step.field, None)
        if len(draft['photos']) >= max(1, min_photos()):
            data[PHOTOS] = True
    draft['field'] = ad_form.next_field(data)


def _photo_refusal(draft: dict, size: int, mime: str) -> str:
    formats = allowed_formats()
    if mime.upper() not in {f'IMAGE/{name}' for name in formats}:
        return get_text('ad_photo_bad_type', formats=', '.join(formats))
    limit = max_bytes_from_setting('LOCAL_LISTING_PHOTO_MAX_SIZE_MB')
    if size > limit:
        return get_text('ad_photo_too_big', mb=limit // (1024 * 1024))
    try:
        check_photo_limit(len(draft['photos']), 1)
    except ValidationError as exc:
        return esc(error_text(exc))
    return ''


def photos(user, state: State, action: str) -> Screen:
    draft = _draft(state)
    _asked_now(draft, PHOTOS)
    if action == 'done':
        need = min_photos()
        if len(draft['photos']) < need:
            return _question(draft, esc(not_enough_photos_text(need)))
        return _save_answer(draft, PHOTOS, True)
    draft['data'].pop(PHOTOS, None)
    draft['album'] = ''
    draft['photos'] = draft['photos'][:-1] if action == 'undo' else []
    draft['order'] = {photo: place for photo, place in draft.get('order', {}).items() if photo in draft['photos']}
    return _question(draft)


# ─── Sending ─────────────────────────────────────────────────────────────────

def agree(user, state: State, name: str) -> Screen:
    draft = _draft(state)
    _asked_now(draft, PREVIEW)
    if name in draft['consents']:
        draft['consents'].remove(name)
    elif name in ad_form.CONSENTS:
        draft['consents'].append(name)
    return _preview(draft)


def send(user, state: State) -> Screen:
    """Hands the draft to a worker: up to fifteen photos are downloaded and processed there."""
    draft = _draft(state)
    draft['field'] = ad_form.next_field(draft['data'])
    if draft['field'] != PREVIEW:
        return _question(draft)
    if set(draft['consents']) != set(ad_form.CONSENTS):
        return Screen(get_text('ad_need_consents'), alert=True)
    check_can_submit(user)
    check_photo_rate(user)
    token = draft['sending'] = new_token()
    draft['sending_until'] = time.time() + SENDING_SECONDS
    return Screen(get_text('ad_sending'), after=lambda: _enqueue(user.telegram_id, token))


def _enqueue(telegram_id: int, token: str) -> Screen | None:
    from telegram_bot.ad_tasks import submit_ad

    try:
        submit_ad.delay(telegram_id, token)
    except Exception as exc:  # noqa: BLE001 - no broker: the draft must not stay locked
        logger.error('ad submission was not queued: %s', type(exc).__name__)
        # Answered here and not by a notice: that goes through the same queue.
        with locked_state(telegram_id) as state:
            if state.draft is None or state.draft['sending'] != token:
                return None
            state.draft['sending'] = ''
            return _preview(state.draft, esc(get_text('ad_send_retry')))
    return None
