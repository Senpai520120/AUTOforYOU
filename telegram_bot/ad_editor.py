"""The ad form in the bot: questions, photos, preview, sending. Every function is one step of ``run_step``."""
import logging
import time

from django.conf import settings
from rest_framework.exceptions import ValidationError

from core.uploads import allowed_formats, max_bytes_from_setting
from local_listings.moderation_notify import listing_title
from local_listings.services import min_photos, not_enough_photos_text
from local_listings.submission import check_can_submit, check_photo_limit, check_photo_rate
from telegram_bot import ad_form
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


def new_draft() -> dict:
    """``data``: field -> answer; ``photos``: Telegram file ids; ``sending``: token of the running task."""
    return {'data': {}, 'photos': [], 'field': ad_form.STEPS[0].field, 'consents': [], 'album': '',
            'sending': '', 'sending_until': 0}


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
    lines = [note, get_text('ad_progress', step=steps.index(step) + 1, total=len(steps)), get_text(step.ask, **context)]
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
    return Screen(get_text('ad_cancelled'), [[form('btn_ad_new', 'new'), mine('btn_ad_mine', 'list')]])


# ─── Answers ─────────────────────────────────────────────────────────────────

def _save_answer(draft: dict, name: str, value) -> Screen:
    data = draft['data']
    dependent = ad_form.DEPENDENT.get(name)
    if dependent and data.get(name) != value:
        data.pop(dependent, None)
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


def answer_text(user, state: State, text: str) -> Screen:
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

def add_photo(user, state: State, file_id: str, size: int, mime: str, album: str) -> Screen | None:
    """None: another photo of an album that already has its answer."""
    draft = _draft(state)
    if draft['field'] != PHOTOS:
        return _current(draft, get_text('ad_use_buttons' if draft['field'] == PREVIEW else 'ad_photo_later'))
    note = _photo_refusal(draft, size, mime)
    if not note:
        draft['photos'].append(file_id)
        draft['data'].pop(PHOTOS, None)  # «Готово» checks the new set again
        note = get_text('ad_photo_added')
    # One answer per outcome of an album: its photos come as separate messages.
    answer = [album, note]
    if album and draft['album'] == answer:
        return None
    draft['album'] = answer
    return _question(draft, note)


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


def _enqueue(telegram_id: int, token: str) -> None:
    from telegram_bot.ad_tasks import submission_failed, submit_ad

    try:
        submit_ad.delay(telegram_id, token)
    except Exception as exc:  # noqa: BLE001 - no broker: the draft must not stay locked
        logger.error('ad submission was not queued: %s', type(exc).__name__)
        submission_failed(telegram_id, token, get_text('ad_send_retry'))
