/** What a person reads when the server refuses. */
import { describe, expect, it, vi } from 'vitest';
import type { FocusEvent, KeyboardEvent, MouseEvent } from 'react';
import { ApiError } from '@/api/client';
import { apiErrorText, isCaptchaFailed } from './captcha';
import { isEmailNotVerified, resendErrorText, resendVerificationEmail } from './email-verify';
import { firstDataMessage, getErrorMessage, tooManyMessagesText, TOO_MANY_ATTEMPTS } from './errors';
import { validityMessage, PASSWORD_MIN_LENGTH } from './field-validity';
import { focusOnMount } from './focus';
import { focusFirstInvalid, keepFieldFocus, splitFieldErrors } from './form-errors';
import { isPlainEnter } from './keyboard';
import { diffPayload, mapFormErrors } from './listing-form';
import { confirmErrorText, connectErrorText, signInErrorText } from './social-login';
import { mockFetch } from './testing/api';
import { phoneErrorText } from './usePhoneReveal';

const LOST = "Немає з'єднання з сервером";

describe('one message for the whole answer', () => {
  it.each([
    [{ detail: 'Ні', name: ['Коротке'] }, 'Ні'], [{ name: ['', 'Коротке'], non_field_errors: ['Разом'] }, 'Разом'], [{ a: '', b: { c: ['  Глибоко '] } }, 'Глибоко'],
    [['', 'Перше'], 'Перше'], ['Текст', 'Текст'], ['  ', null], [{}, null], [[], null], [null, null], [undefined, null], [5, null], [{ detail: ' ' }, null], [{ detail: 5, a: [null] }, null],
  ])('%j', (data, text) => expect(firstDataMessage(data)).toBe(text));

  it.each([
    [401, {}, 'Немає доступу'], [403, { detail: 'secret' }, 'Немає доступу'], [404, {}, 'Не знайдено'], [429, {}, 'Забагато запитів, спробуйте пізніше'],
    [500, { detail: 'Traceback' }, 'Сервіс тимчасово недоступний'], [503, {}, 'Сервіс тимчасово недоступний'], [400, { detail: 'Невірно' }, 'Невірно'], [400, {}, 'Не вдалося виконати запит'],
    [403, null, 'Немає доступу'], [403, { code: 'email_not_verified' }, 'Підтвердіть email, щоб виконати цю дію. Це можна зробити в кабінеті.'],
    [400, { code: 'email_not_verified' }, 'email_not_verified'],
  ])('%s %j', (status, data, text) => expect(getErrorMessage(new ApiError(status, data))).toBe(text));

  it('anything that is not an answer is a lost connection', () => expect(getErrorMessage(new TypeError('Failed to fetch'))).toBe(LOST));

  it('the limit of a new account says when to write again', () => {
    expect(tooManyMessagesText({ code: 'new_account_limit', detail: 'Через годину' })).toBe('Через годину');
    for (const data of [null, {}, { detail: 'Через годину' }, { code: 'new_account_limit' }]) expect(tooManyMessagesText(data)).toBe('Забагато повідомлень, зачекайте');
  });
});

describe('the check against robots', () => {
  it('service words are not shown', () => {
    expect(apiErrorText(new ApiError(400, { code: 'x', captcha_required: true, a: ['1', 2], b: 'c', d: 5 }), 'f')).toBe('1. 2. c');
    for (const err of [new ApiError(400, { code: 'x', captcha_required: 'y' }), new ApiError(400, null), new ApiError(400, 'text'), new Error('down')]) expect(apiErrorText(err, 'f')).toBe('f');
  });
  it('its refusal is recognised', () => {
    expect(isCaptchaFailed(new ApiError(400, { code: 'captcha_failed' }))).toBe(true);
    for (const err of [new ApiError(400, { code: 'x' }), new ApiError(400, null), { data: { code: 'captcha_failed' } }]) expect(isCaptchaFailed(err)).toBe(false);
  });
  it('the phone of a seller', () => {
    const GENERIC = 'Не вдалося завантажити номер. Спробуйте ще раз.';
    expect(phoneErrorText(new ApiError(400, { code: 'captcha_failed' }))).toBe('Не вдалося пройти перевірку. Спробуйте ще раз.');
    expect(phoneErrorText(new ApiError(404, {}))).toBe('Оголошення більше недоступне.');
    expect([429, 503].map((s) => phoneErrorText(new ApiError(s, { detail: 'Ліміт' })))).toEqual(['Ліміт', 'Ліміт']);
    expect([phoneErrorText(new ApiError(429, {})), phoneErrorText(new ApiError(500, { detail: 'Traceback' })), phoneErrorText(new Error('down'))]).toEqual([GENERIC, GENERIC, GENERIC]);
  });
});

describe('errors next to the fields', () => {
  it('known fields apart, the rest in one text', () => {
    expect(splitFieldErrors(new ApiError(400, { email: ['a', 'b'], name: 'c', detail: 'd', phone: [] }), ['email', 'name', 'phone'], 'f'))
      .toEqual({ fieldErrors: { email: 'a. b', name: 'c' }, general: 'd' });
    expect(splitFieldErrors(new ApiError(400, { email: ['a'] }), ['email'], 'f')).toEqual({ fieldErrors: { email: 'a' }, general: '' });
  });
  it('without a known field there is always some text', () => {
    expect(splitFieldErrors(new ApiError(400, { other: ['x'] }), ['email'], 'f')).toEqual({ fieldErrors: {}, general: 'x' });
    expect(splitFieldErrors(new ApiError(400, { email: 5 }), ['email'], 'f')).toEqual({ fieldErrors: {}, general: 'f' });
    for (const err of [new Error('down'), new ApiError(500, null), new ApiError(500, 'text')]) expect(splitFieldErrors(err, ['email'], 'f')).toEqual({ fieldErrors: {}, general: 'f' });
  });

  it('the ad form: every refusal is visible somewhere', () => {
    expect(mapFormErrors(new ApiError(400, { price: ['Мало', 'Ще'], currency: ['Не та'], odd: { a: ['x'], b: 'y' }, detail: 'Разом', non_field_errors: ['І ще'], city: [], year: null })))
      .toEqual({ price: 'Мало Ще', _general: 'Валюта: Не та odd: x y Разом І ще' });
    expect(mapFormErrors(new ApiError(400, { price: ['Мало'] }))).toEqual({ price: 'Мало' });
    expect(mapFormErrors(new ApiError(400, ['a', '', 'b']))).toEqual({ _general: 'a b' });
    expect(mapFormErrors(new ApiError(400, 'Текст'))).toEqual({ _general: 'Текст' });
    for (const data of [{}, null, [], '', 5]) expect(mapFormErrors(new ApiError(400, data))).toEqual({ _general: 'Не вдалося виконати запит' });
    expect(mapFormErrors(new ApiError(500, { price: ['x'] }))).toEqual({ _general: 'Сервіс тимчасово недоступний' });
    expect(mapFormErrors(new Error('down'))).toEqual({ _general: LOST });
  });
  it('the ad form: the limit of new ads', () => {
    expect(mapFormErrors(new ApiError(429, { detail: 'Забагато нових оголошень' }))).toEqual({ _general: 'Забагато нових оголошень' });
    for (const data of [null, {}, { detail: '' }, { detail: ['x'] }]) expect(mapFormErrors(new ApiError(429, data))).toEqual({ _general: 'Забагато спроб. Спробуйте за кілька хвилин' });
  });
  it('an edit sends only what has changed', () => {
    const before = { price: '1000.00', city: 5, description: 'a', color: undefined } as unknown as Parameters<typeof diffPayload>[1];
    expect(diffPayload({ price: '1000', city: '5', description: 'a', color: '' }, before)).toEqual({});
    expect(diffPayload({ price: '1001', city: null, description: 'b', color: 'red', customs_cleared: false }, before))
      .toEqual({ price: '1001', city: null, description: 'b', color: 'red', customs_cleared: false });
  });
});

describe('fields of the browser', () => {
  const input = (html: string, value: string) => {
    document.body.innerHTML = html;
    const el = document.querySelector('input')!;
    el.value = value;
    return el;
  };
  it('says what is wrong and how to fix it', () => {
    expect(validityMessage(input('<input required>', ''))).toBe('Заповніть це поле');
    expect(validityMessage(input('<input required>', 'x'))).toBe('');
    expect(validityMessage(input('<input type="email">', 'name'))).toBe('Не вистачає @ в адресі');
    expect(validityMessage(input('<input type="email">', 'name@'))).toBe('Перевірте адресу: має бути вигляд name@example.com');
    expect(validityMessage(input('<input type="url">', 'name'))).toBe('Перевірте значення');
    expect(validityMessage(input('<input pattern="\\d+">', 'x'))).toBe('Перевірте формат');
    expect(validityMessage(input('<input pattern="\\d+" title="Лише цифри">', 'x'))).toBe('Лише цифри');
    const own = input('<input>', 'x');
    own.setCustomValidity('Своє');
    expect(validityMessage(own)).toBe('Своє');
    const short = { validity: { tooShort: true }, minLength: PASSWORD_MIN_LENGTH, value: 'abc' } as HTMLInputElement;
    expect(validityMessage(short)).toBe('Мінімум 8 символів (зараз 3)');
  });

  it('the focus goes to the first wrong field, else to the message of the form', () => {
    const scroll = vi.fn();
    HTMLElement.prototype.scrollIntoView = scroll;
    document.body.innerHTML = '<form><p data-form-error tabindex="-1"></p><input id="ok"><input id="a" aria-invalid="true"><input id="b" aria-invalid="true"></form><form id="two"><p id="m" data-form-error tabindex="-1"></p></form><form id="three"></form>';
    const [one, two, three] = document.querySelectorAll('form');
    focusFirstInvalid(one);
    expect(document.activeElement?.id).toBe('a');
    expect(scroll).toHaveBeenCalledWith({ block: 'center' });
    focusFirstInvalid(two);
    expect(document.activeElement?.id).toBe('m');
    focusFirstInvalid(three);
    focusFirstInvalid(null);
    expect(document.activeElement?.id).toBe('m');
    focusOnMount(null);
    focusOnMount(document.querySelector<HTMLElement>('#ok'));
    expect(document.activeElement?.id).toBe('ok');
  });

  it('a press on the button keeps the focus; Enter of an input method is not a command', () => {
    const preventDefault = vi.fn();
    keepFieldFocus({ preventDefault } as unknown as MouseEvent & FocusEvent);
    expect(preventDefault).toHaveBeenCalledOnce();
    const enter = (key: string, isComposing: boolean, keyCode: number) => isPlainEnter({ key, keyCode, nativeEvent: { isComposing } } as unknown as KeyboardEvent);
    expect([enter('Enter', false, 13), enter('Enter', true, 13), enter('Enter', false, 229), enter('a', false, 65)]).toEqual([true, false, false, false]);
  });
});

describe('sign in', () => {
  it('a letter that was not sent', async () => {
    expect(resendErrorText(new ApiError(429, {}))).toBe(TOO_MANY_ATTEMPTS);
    expect(resendErrorText(new ApiError(503, { detail: 'Не налаштовано' }))).toBe('Не налаштовано');
    for (const err of [new ApiError(503, null), new ApiError(503, { detail: '' }), new ApiError(503, { detail: 5 }), new ApiError(500, { detail: 'x' }), new Error('down')]) {
      expect(resendErrorText(err)).toBe('Не вдалося надіслати лист. Спробуйте пізніше.');
    }
    expect([[403, 'email_not_verified'], [400, 'email_not_verified'], [403, 'x']].map(([s, code]) => isEmailNotVerified(new ApiError(s as number, { code })))).toEqual([true, false, false]);
    expect([isEmailNotVerified(new ApiError(403, null)), isEmailNotVerified({ status: 403, data: { code: 'email_not_verified' } })]).toEqual([false, false]);
    document.cookie = 'csrftoken=a';
    const fetch = mockFetch(() => ({}));
    await resendVerificationEmail();
    expect(fetch).toHaveBeenCalledWith('http://localhost:8000/api/v1/auth/verify-email/resend/', expect.objectContaining({ method: 'POST' }));
  });

  it('through Google and Telegram', () => {
    expect([signInErrorText(null, 'google'), connectErrorText(null, 'google'), signInErrorText('', null)]).toEqual(['', '', '']);
    expect(signInErrorText('no_account', 'google')).toContain('Акаунта з цим Google ще немає');
    expect(signInErrorText('not_allowed', 'telegram')).toContain('Увійти через Telegram у цей акаунт не можна. Увійдіть паролем і підключіть Telegram');
    expect(signInErrorText('cancelled', 'telegram')).toBe('Вхід через Telegram скасовано.');
    expect(signInErrorText('other', '<b>')).toBe('Не вдалося увійти через зовнішній сервіс. Спробуйте ще раз.');
    expect(connectErrorText('taken', 'google')).toBe('Цей акаунт Google вже використовується. Оберіть інший.');
    expect(connectErrorText('already_connected', 'telegram')).toBe('Уже підключено інший акаунт Telegram. Спочатку відключіть його.');
    expect(connectErrorText('email_not_verified', 'google')).toBe('Спочатку підтвердіть email за посиланням із листа.');
    expect(connectErrorText('cancelled', 'google')).toBe('Підключення Google скасовано.');
    expect(connectErrorText('other', null)).toBe('Не вдалося підключити зовнішній сервіс. Спробуйте ще раз.');
    expect([signInErrorText('throttled', 'google'), connectErrorText('throttled', 'google')]).toEqual([TOO_MANY_ATTEMPTS, TOO_MANY_ATTEMPTS]);
  });

  it('through Telegram without an account does not ask to register first', () => {
    const text = signInErrorText('no_account', 'telegram');
    expect(text).toContain('Акаунта з цим Telegram ще немає. Натисніть «Увійти через Telegram» ще раз');
    expect(text).not.toContain('Спочатку зареєструйтеся');
  });

  it.each([
    [null, ''],
    ['wrong_account', 'Це інший Telegram. Підтвердьте тим, який підключено до цього акаунта.'],
    ['not_allowed', 'Зараз цю дію підтвердити не можна. Увійдіть ще раз і повторіть.'],
    ['mail_unavailable', 'Відправка листів тимчасово не працює. Спробуйте пізніше.'],
    ['cancelled', 'Підтвердження в Telegram скасовано.'],
    ['throttled', TOO_MANY_ATTEMPTS],
    ['failed', 'Не вдалося підтвердити через Telegram. Спробуйте ще раз.'],
  ])('a refused confirmation in Telegram: %s', (code, text) => expect(confirmErrorText(code)).toBe(text));
});

describe('an error of the ad form', () => {
  it.each(['make_id', 'model_id', 'year', 'mileage_km', 'engine_cc', 'price', 'region', 'city', 'description', 'contact_phone', 'agreed_to_rules', 'legal_confirmed',
    'drive_type', 'color', 'customs_cleared', 'accident', 'vin', 'auction_history_url', 'plate_number', 'engine_power_hp', 'owners_count', 'exchange_note'])(
    'stands at its field: %s', (field) => expect(mapFormErrors(new ApiError(400, { [field]: ['x'] }))).toEqual({ [field]: 'x' }));
  it.each(['make', 'model', 'import_origin', 'doors', 'was_taxi', 'exchange', 'fuel_type', 'transmission', 'body_type', 'condition', 'currency', 'price_type', 'images'])(
    'without a place at the field is named in words: %s', (field) => expect(mapFormErrors(new ApiError(400, { [field]: ['x'] }))._general).toMatch(/^[А-ЯІЇЄ][а-яіїєА-ЯІЇЄ ]+: x$/));
});
