/** Small helpers of one or two rules each. */
import { describe, expect, it, vi } from 'vitest';
import { parseBlogText, parseInline } from './blog-text';
import { accountTypesWithProfile, cabinetGroupOrder, isForAccountTypes } from './cabinet';
import { channelUrl, isChannelName } from './channel';
import { getContacts } from './contacts';
import { accidentLabel, customsLabel, damageLabel, exchangeLabel, leadStatusLabel, memberSinceLabel, moderationTermText, optionsOf, powerLabel, taxiLabel } from './labels';
import * as labels from './labels';
import { parseNextSteps } from './lead-next-steps';
import { PUBLIC_STATUSES } from './local-status';
import { isLocalMediaUrl } from './media';
import { trackCalculatorVisitOnce, trackHomeVisitOnce, trackLandingVisitOnce } from './metrics';
import { POPULAR_MAKES, POPULAR_MAKES_FIRST } from './popular-makes';
import { recallSystem } from './recall-systems';
import { buildReport, reportError } from './reportError';
import * as services from './services';
import { carLabel, daysLabel, offerPriceLabel, priceFromLabel } from './services';
import { telegramBotUrl, telegramChannelUrl } from './telegram-links';
import { mockFetch } from './testing/api';
import { plain } from './testing/text';
import type { Listing, SiteSettings } from './types';
import { cn, listingSlug } from './utils';
import { listingPhotoTransition } from './view-transitions';

describe('the text of an article', () => {
  it('links of this and other sites, the rest stays text', () => {
    expect(parseInline('до [сайт](https://x.test/a) і [авто](/ua) кінець')).toEqual(['до ', { text: 'сайт', href: 'https://x.test/a' }, ' і ', { text: 'авто', href: '/ua' }, ' кінець']);
    expect(parseInline('[a](/a)[b](HTTP://x.test)')).toEqual([{ text: 'a', href: '/a' }, { text: 'b', href: 'HTTP://x.test' }]);
    for (const text of ['[a](javascript:alert(1))', '[a](//evil.test)', '[a](/\\evil.test)', '[a](ftp://x)', '[a](x/https://y)', '[](/a)', '[a]( /a)', '[a]()']) expect(parseInline(text)).toEqual([text]);
    expect(parseInline('')).toEqual([]);
  });
  it('headings, lists and paragraphs', () => {
    expect(parseBlogText('## Один\nтекст\n  далі  \n\n### Два\n- a\n- b\n1. c\n2. d\nпісля\n- e\n\n- f')).toEqual([
      { type: 'h2', content: ['Один'] }, { type: 'p', content: ['текст\nдалі'] }, { type: 'h3', content: ['Два'] }, { type: 'ul', items: [['a'], ['b']] },
      { type: 'ol', items: [['c'], ['d']] }, { type: 'p', content: ['після'] }, { type: 'ul', items: [['e']] }, { type: 'ul', items: [['f']] },
    ]);
  });
  it('signs that only look like a format stay text', () => {
    for (const text of ['#Тег', '##Тег', '# Один', '#### Чотири', '-без пробілу', '1.5 літра', '10.', 'a ## b', 'a - b', 'у 2020. році']) {
      expect(parseBlogText(text), text).toEqual([{ type: 'p', content: [text] }]);
    }
    expect(parseBlogText('12.  a')).toEqual([{ type: 'ol', items: [['a']] }]);
    expect([parseBlogText(''), parseBlogText('\n\n')]).toEqual([[], []]);
  });
});

describe('links to Telegram', () => {
  it('only names Telegram allows', () => {
    expect(['abcde', 'a_1bc', 'a'.repeat(32)].every(isChannelName)).toBe(true);
    for (const name of ['abcd', 'a'.repeat(33), '1abcd', '_abcd', 'ab-cde', 'abcde ', ' abcde', 'абвгд', '', null, undefined]) expect(isChannelName(name)).toBe(false);
    expect([channelUrl('abcde'), channelUrl('a/../b')]).toEqual(['https://t.me/abcde', null]);
  });
  it('of the settings', () => {
    expect(telegramChannelUrl({ telegram_channel_url: ' https://t.me/x ' })).toBe('https://t.me/x');
    for (const url of ['http://t.me/x', 'https://t.me.evil.test/x', 'https://tAme/x', 'x https://t.me/x', '', undefined]) expect(telegramChannelUrl({ telegram_channel_url: url })).toBe('');
    expect(['bot', '@bot', ' @bot '].map((n) => telegramBotUrl({ telegram_bot_username: n }))).toEqual(Array(3).fill('https://t.me/bot'));
    for (const name of ['', '@', 'a b', 'a/b', '/ab', '@@bot', undefined]) expect(telegramBotUrl({ telegram_bot_username: name })).toBe('');
    expect([telegramChannelUrl(null), telegramBotUrl(null)]).toEqual(['', '']);
  });
});

it('contacts: only what is filled in', () => {
  const s = { phone: '+380 (67) 123-45-67', support_email: 's@x.test', privacy_email: 'p@x.test', telegram_channel_url: 'https://t.me/x', telegram_bot_username: 'bot',
    viber_url: 'viber://chat', owner_legal_form: 'fop', owner_legal_name: 'Тест', owner_code: '1', owner_address: 'Київ' };
  expect(getContacts(s as unknown as SiteSettings)).toEqual({
    channels: [
      { label: 'Телефон', text: '+380 (67) 123-45-67', href: 'tel:+380671234567' }, { label: 'Email', text: 's@x.test', href: 'mailto:s@x.test' },
      { label: 'Email щодо персональних даних', text: 'p@x.test', href: 'mailto:p@x.test' }, { label: 'Telegram-канал', text: 't.me/x', href: 'https://t.me/x' },
      { label: 'Telegram-бот', text: 't.me/bot', href: 'https://t.me/bot' }, { label: 'Viber', text: 'Написати у Viber', href: 'viber://chat' },
    ],
    requisites: [{ label: 'Власник', text: 'ФОП Тест' }, { label: 'ЄДРПОУ / РНОКПП', text: '1' }, { label: 'Адреса', text: 'Київ' }],
  });
  for (const empty of [null, {}, { phone: ' ' }]) expect(getContacts(empty as SiteSettings | null)).toEqual({ channels: [], requisites: [] });
});

describe('photos of this computer go past the optimizer', () => {
  it.each([['/media/1.jpg', true], ['http://localhost/media/1.jpg', true], ['http://127.0.0.1:8000/1.jpg', true], ['http://[::1]/1.jpg', true], ['/static/1.jpg', false], ['/x/media/1.jpg', false],
    ['//localhost/1.jpg', false], ['https://cdn.example/media/1.jpg', false], ['https://localhost.evil.test/1.jpg', false], ['1.jpg', false], ['', false], [null, false], [{ src: '/media/1.jpg' }, false]])(
    '%s', (src, local) => expect(isLocalMediaUrl(src)).toBe(local));
});

describe('the cabinet', () => {
  it('a master profile makes a master', () => {
    expect(accountTypesWithProfile({ account_types: ['dealer'], has_master_profile: true })).toEqual(['dealer', 'master']);
    expect(accountTypesWithProfile({ account_types: ['master'], has_master_profile: true })).toEqual(['master']);
    expect(accountTypesWithProfile({ account_types: ['dealer'], has_master_profile: false })).toEqual(['dealer']);
    expect(accountTypesWithProfile({ has_master_profile: false } as Parameters<typeof accountTypesWithProfile>[0])).toEqual([]);
  });
  it('chosen groups go first, right after the work queue', () => {
    expect(cabinetGroupOrder([])).toEqual(['work', 'import', 'ua', 'services', 'repair', 'account']);
    expect(cabinetGroupOrder(['private'])).toEqual(cabinetGroupOrder([]));
    expect(cabinetGroupOrder(['master'])).toEqual(['work', 'services', 'import', 'ua', 'repair', 'account']);
    expect(cabinetGroupOrder(['importer', 'dealer', 'master'])).toEqual(['work', 'services', 'ua', 'import', 'repair', 'account']);
  });
  it('items for a type; no type is a private person', () => {
    expect([isForAccountTypes(undefined, []), isForAccountTypes(['private'], []), isForAccountTypes(['master'], []), isForAccountTypes(['private'], ['master']), isForAccountTypes(['dealer', 'master'], ['master'])])
      .toEqual([true, true, false, false, true]);
  });
});

describe('labels', () => {
  it('unknown values stay readable', () => {
    expect([leadStatusLabel('new'), leadStatusLabel('odd'), leadStatusLabel('odd', 'Інше')]).toEqual(['Нова', 'odd', 'Інше']);
    expect([damageLabel(' Front End '), damageLabel('Odd Damage')]).toEqual(['передня частина', 'Odd Damage']);
    expect([recallSystem('AIR BAGS:FRONTAL'), recallSystem('ENGINE '), recallSystem('NEW THING:X'), recallSystem(''), recallSystem(':x'), recallSystem('UNKNOWN OR OTHER')])
      .toEqual(['Подушки безпеки', 'Двигун', 'NEW THING', 'Без вказаного вузла', 'Без вказаного вузла', 'Без вказаного вузла']);
  });
  it('member since', () => {
    expect([memberSinceLabel('2026-03'), memberSinceLabel('2025-12'), memberSinceLabel('2025-01')]).toEqual(['на сайті з березня 2026', 'на сайті з грудня 2025', 'на сайті з січня 2025']);
    for (const wrong of ['2026-13', '2026-00', '2026-3', '2026-03-01', 'x2026-03', '', null, undefined]) expect(memberSinceLabel(wrong)).toBe('');
  });
  it('an answer nobody gave is not shown', () => {
    for (const label of [customsLabel, accidentLabel, taxiLabel, exchangeLabel]) {
      expect([label(null), label(undefined)]).toEqual(['', '']);
      expect(label(true)).not.toBe(label(false));
    }
    expect([customsLabel(true), accidentLabel(false), taxiLabel(true), exchangeLabel(false)]).toEqual(['Розмитнене', 'Без ДТП', 'Був у таксі', 'Без обміну']);
    expect([customsLabel(false), accidentLabel(true), taxiLabel(false), exchangeLabel(true)]).toEqual(['Не розмитнене', 'Після ДТП', 'Не був у таксі', 'Можливий']);
  });
  it('numbers in words', () => {
    expect([powerLabel(150), moderationTermText(24)]).toEqual(['150 к.с. (110 кВт)', 'Орієнтовний строк модерації — до 24 год.']);
    for (const none of [0, -1, null, undefined]) expect(moderationTermText(none)).toBe('');
    expect(optionsOf({ a: 'А', b: 'Б' })).toEqual([{ value: 'a', label: 'А' }, { value: 'b', label: 'Б' }]);
    expect([1, 2, 5].map(daysLabel)).toEqual(['1 день', '2 дні', '5 днів']);
  });
  it('prices of masters and the car of a request', () => {
    expect(priceFromLabel({ price_from: null, currency: 'UAH' })).toBe('ціна за домовленістю');
    expect(plain(priceFromLabel({ price_from: '1500.00', currency: 'EUR' }))).toBe('від 1 500 €');
    expect(plain(offerPriceLabel({ price_uah: '1500', price_type: 'from' }))).toBe('від 1 500 грн');
    expect(plain(offerPriceLabel({ price_uah: '1500', price_type: 'exact' }))).toBe('1 500 грн');
    expect([carLabel({ car_make: 'BMW', car_model: 'X5', car_year: 2020 }), carLabel({ car_make: 'BMW', car_model: '', car_year: null })]).toEqual(['BMW X5 2020', 'BMW']);
  });
});

it('steps after a request: one per line, six at most', () => {
  expect(parseNextSteps(' a \r\n\n b\nc\nd\ne\nf\ng')).toEqual(['a', 'b', 'c', 'd', 'e', 'f']);
  expect([parseNextSteps(null), parseNextSteps(undefined)]).toEqual([[], []]);
});

it('an address of a lot starts with its number', () => {
  const lot = (make: string, model: string) => listingSlug({ id: 42, vehicle_detail: { make, model, year: 2020 } } as Listing);
  expect([lot('Toyota', 'Camry'), lot('Mercedes-Benz', 'C 300 / AMG'), lot('ЗАЗ', '968')]).toEqual(['42-toyota-camry-2020', '42-mercedes-benz-c-300-amg-2020', '42-968-2020']);
  expect(listingPhotoTransition(1)).not.toBe(listingPhotoTransition(2));
});

it('the later class wins; lists make sense', () => {
  expect(cn('p-2', false, ['p-4', { hidden: true, flex: false }])).toBe('p-4 hidden');
  expect(PUBLIC_STATUSES).toEqual(['active', 'sold']);
  expect(new Set(POPULAR_MAKES).size).toBe(POPULAR_MAKES.length);
  expect(POPULAR_MAKES_FIRST).toBeLessThan(POPULAR_MAKES.length);
});

describe('reports without personal data', () => {
  it('an error: the address without the query, texts cut', () => {
    expect(buildReport({ message: 'm'.repeat(600), digest: 'd'.repeat(200) }, `/${'p'.repeat(400)}`)).toEqual({ message: 'm'.repeat(500), digest: 'd'.repeat(100), path: `/${'p'.repeat(299)}`, component: 'frontend' });
    expect(buildReport({}, '/reset?token=secret#x', 'frontend-ssr')).toEqual({ message: 'Unknown error', digest: '', path: '/reset', component: 'frontend-ssr' });
    expect(buildReport({}, '/a#x?y').path).toBe('/a');
  });
  it('goes without cookies and never breaks the page', async () => {
    window.history.replaceState(null, '', '/ua?token=secret');
    const fetch = mockFetch(() => new Error('down'));
    reportError({ message: 'x' });
    await Promise.resolve();
    expect(fetch).toHaveBeenCalledExactlyOnceWith('http://localhost:8000/api/v1/monitoring/client-errors/', {
      method: 'POST', body: JSON.stringify({ message: 'x', digest: '', path: '/ua', component: 'frontend' }), headers: { 'Content-Type': 'application/json' }, keepalive: true, credentials: 'omit',
    });
  });
  it('a visit is counted once per tab', () => {
    window.sessionStorage.clear();
    const fetch = mockFetch(() => ({}));
    for (let i = 0; i < 2; i++) { trackCalculatorVisitOnce(); trackLandingVisitOnce(); trackHomeVisitOnce(); }
    expect(fetch.mock.calls.map(([, init]) => init!.body)).toEqual(['{"key":"calculator_visit"}', '{"key":"landing_visit"}', '{"key":"home_visit"}']);
    expect(fetch.mock.calls[0]).toEqual(['http://localhost:8000/api/v1/metrics/event/', expect.objectContaining({ method: 'POST', headers: { 'Content-Type': 'application/json' }, keepalive: true, credentials: 'omit' })]);
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked'); });
    trackHomeVisitOnce();
    expect(fetch).toHaveBeenCalledTimes(4);
    vi.stubGlobal('fetch', () => { throw new Error('no fetch'); });
    expect(() => trackHomeVisitOnce()).not.toThrow();
  });
});

describe('the counter of AI visits', () => {
  it('sends the key of the server and complains once until it works again', async () => {
    vi.resetModules();
    const { sendAgentVisit } = await import('./agent-counter');
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const send = () => sendAgentVisit('http://b', 'secret', 'ai_referral');
    const fetch = mockFetch(() => ({ body: {} }));
    await send();
    expect(fetch).toHaveBeenCalledExactlyOnceWith('http://b/api/v1/metrics/agent/', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Internal-SSR-Key': 'secret' }, body: '{"key":"ai_referral"}', redirect: 'error', signal: expect.any(AbortSignal),
    });
    expect(warn).not.toHaveBeenCalled();
    mockFetch(() => ({ status: 403 }));
    await send();
    await send();
    expect(warn.mock.calls).toEqual([['agent traffic counter failed: HTTP 403']]);
    mockFetch(() => ({}));
    await send();
    mockFetch(() => new TypeError('down'));
    await send();
    expect(warn).toHaveBeenLastCalledWith('agent traffic counter failed: TypeError');
    expect(warn).toHaveBeenCalledTimes(2);
  });
});

it('no label of the site is empty', () => {
  const empty: string[] = [];
  const walk = (name: string, value: unknown) => {
    if (typeof value === 'string') { if (!value.trim()) empty.push(name); }
    else if (value && typeof value === 'object') {
      if (!Object.keys(value).length) empty.push(name);
      for (const [key, inner] of Object.entries(value)) walk(`${name}.${key}`, inner);
    }
  };
  for (const [name, value] of Object.entries({ ...labels, ...services })) walk(name, value);
  expect(empty).toEqual([]);
});

it('lines of an article keep all their words', () => {
  expect(parseBlogText('##   Два слова\n-   три слова тут\n1.   ще два')).toEqual([
    { type: 'h2', content: ['Два слова'] }, { type: 'ul', items: [['три слова тут']] }, { type: 'ol', items: [['ще два']] },
  ]);
});
