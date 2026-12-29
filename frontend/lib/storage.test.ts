/** What the browser keeps, and only with whose permission. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

type Consent = typeof import('./consent');
let consent: Consent;
let changes = 0;
const onChange = () => { changes += 1; };

const block = () => {
  for (const name of ['getItem', 'setItem', 'removeItem'] as const) {
    vi.spyOn(Storage.prototype, name).mockImplementation(() => { throw new Error('blocked'); });
  }
};
beforeEach(async () => {
  vi.useFakeTimers({ now: new Date('2026-12-21T12:00:00Z') });
  vi.resetModules();
  window.localStorage.clear();
  window.sessionStorage.clear();
  window.history.replaceState(null, '', '/');
  document.cookie = 'has_session=1';
  consent = await import('./consent');
  changes = 0;
  window.addEventListener('consent:change', onChange);
});
afterEach(() => { window.removeEventListener('consent:change', onChange); vi.useRealTimers(); });

describe('consent', () => {
  it('nothing is chosen at the first visit, and trackers may not run', () => {
    expect([consent.getConsent(), consent.readConsent(), consent.hasAnalyticsConsent()]).toEqual([null, null, false]);
  });
  it('the choice is kept with its version and time', () => {
    consent.registerLegalVersion('v2');
    consent.setConsent('all');
    expect(consent.readConsent()).toEqual({ level: 'all', version: 'v2', ts: '2026-12-21T12:00:00.000Z' });
    expect(consent.hasAnalyticsConsent()).toBe(true);
    consent.setConsent('necessary', 'v9');
    expect(consent.readConsent()).toMatchObject({ level: 'necessary', version: 'v9' });
    expect([consent.getConsent(), consent.hasAnalyticsConsent()]).toEqual(['necessary', false]);
    expect(changes).toBe(3);
  });
  it('without a version null is kept', () => {
    consent.setConsent('all');
    expect(consent.readConsent()?.version).toBeNull();
  });
  it('a new version of the documents asks again only when it must', () => {
    consent.setConsent('all', 'v1');
    consent.registerLegalVersion('v2');
    expect(consent.hasAnalyticsConsent()).toBe(true);
    consent.registerLegalVersion('v2', true);
    expect(consent.hasAnalyticsConsent()).toBe(false);
    consent.registerLegalVersion('v1', true);
    expect(consent.hasAnalyticsConsent()).toBe(true);
    consent.registerLegalVersion(null, true);
    expect(consent.hasAnalyticsConsent()).toBe(true);
    changes = 0;
    consent.registerLegalVersion(undefined, true);
    expect(changes).toBe(0);
    consent.registerLegalVersion(undefined);
    expect(changes).toBe(1);
  });
  it.each([
    [null, null], ['all', { level: 'all', version: null, ts: null }], ['necessary', { level: 'necessary', version: null, ts: null }], ['yes', null], ['{', null], ['null', null], ['5', null],
    ['{"level":"some"}', null], ['{"level":"all","version":5,"ts":5}', { level: 'all', version: null, ts: null }], ['{"level":"all","version":"1","ts":"t"}', { level: 'all', version: '1', ts: 't' }],
  ])('the stored value %s', (raw, parsed) => expect(consent.parseConsent(raw)).toEqual(parsed));

  it('refusing and taking back erase what was kept for convenience', () => {
    const fill = () => { for (const key of ['recently_viewed_listings', 'listing_draft:1', 'listing_draft:2', 'other']) window.localStorage.setItem(key, '1'); };
    const keys = () => Object.keys(window.localStorage).filter((k) => k !== 'cookie_consent').sort();
    fill();
    consent.setConsent('all');
    expect(keys()).toHaveLength(4);
    consent.setConsent('necessary');
    expect(keys()).toEqual(['other']);
    fill();
    consent.clearConsent();
    expect(keys()).toEqual(['other']);
    expect(consent.getConsent()).toBeNull();
    expect(changes).toBe(3);
    fill();
    consent.clearListingDrafts(2);
    expect(keys()).toEqual(['listing_draft:2', 'other', 'recently_viewed_listings']);
  });
  it('subscriptions hear this tab and the others until they are closed', () => {
    const heard = vi.fn();
    const stop = consent.subscribeConsent(heard);
    consent.setConsent('all');
    window.dispatchEvent(new Event('storage'));
    expect(heard).toHaveBeenCalledTimes(2);
    stop();
    consent.setConsent('all');
    window.dispatchEvent(new Event('storage'));
    expect(heard).toHaveBeenCalledTimes(2);
    const opened = vi.fn();
    const close = consent.subscribeConsentOpen(opened);
    consent.openConsentSettings();
    close();
    consent.openConsentSettings();
    expect(opened).toHaveBeenCalledOnce();
  });
  it('a blocked storage does not break the page', () => {
    block();
    expect(() => { consent.setConsent('all'); consent.clearConsent(); consent.setConsent('necessary'); }).not.toThrow();
    expect(consent.getConsent()).toBeNull();
  });
});

describe('recently viewed', () => {
  it('newest first, without repeats, twelve at most', async () => {
    const viewed = await import('./recently-viewed');
    expect(viewed.readRecentlyViewed()).toEqual([]);
    for (let id = 1; id <= 14; id++) viewed.rememberViewed(id);
    viewed.rememberViewed(5);
    expect(viewed.readRecentlyViewed()).toEqual([5, 14, 13, 12, 11, 10, 9, 8, 7, 6, 4, 3]);
    expect(JSON.parse(window.localStorage.getItem('recently_viewed_listings')!)).toHaveLength(12);
    viewed.forgetViewed(14);
    expect(viewed.readRecentlyViewed()).toEqual([5, 13, 12, 11, 10, 9, 8, 7, 6, 4, 3]);
  });
  it('a broken value is read as far as it makes sense', async () => {
    const { readRecentlyViewed, rememberViewed } = await import('./recently-viewed');
    for (const [raw, ids] of [['[1,"2",0,-3,1.5,4]', [1, 4]], ['{"a":1}', []], ['{', []], [JSON.stringify(Array.from({ length: 20 }, (_, i) => i + 1)), Array.from({ length: 12 }, (_, i) => i + 1)]] as const) {
      window.localStorage.setItem('recently_viewed_listings', raw);
      expect(readRecentlyViewed()).toEqual(ids);
    }
    block();
    expect(readRecentlyViewed()).toEqual([]);
    expect(() => rememberViewed(1)).not.toThrow();
  });
});

describe('the draft of an ad', () => {
  const load = async () => import('./listing-draft');
  const DAY = 86_400_000;
  it('is kept per account and only with the consent and a session', async () => {
    const draft = await load();
    draft.saveListingDraft(1, { make: 'BMW' });
    expect(window.localStorage.getItem('listing_draft:1')).toBeNull();
    consent.setConsent('all');
    draft.saveListingDraft(1, { make: 'BMW' });
    expect(draft.readListingDraft(1)).toEqual({ savedAt: Date.now(), fields: { make: 'BMW' } });
    expect(draft.readListingDraft(2)).toBeNull();
    document.cookie = 'has_session=0';
    draft.saveListingDraft(1, { make: 'Audi' });
    expect(draft.readListingDraft(1)?.fields).toEqual({ make: 'BMW' });
    window.localStorage.setItem('cookie_consent', 'necessary');
    expect(draft.readListingDraft(1)).toBeNull();
  });
  it('an empty form removes it: choices made beforehand say nothing', async () => {
    const draft = await load();
    consent.setConsent('all');
    draft.saveListingDraft(1, { make: 'BMW' });
    draft.saveListingDraft(1, { make: '', currency: 'USD', year: undefined });
    expect(draft.readListingDraft(1)).toBeNull();
    draft.saveListingDraft(1, { accident: false });
    expect(draft.readListingDraft(1)?.fields).toEqual({ accident: false });
    draft.clearListingDraft(1);
    expect(draft.readListingDraft(1)).toBeNull();
  });
  it('lives seven days; old and broken ones of any account are erased', async () => {
    const draft = await load();
    consent.setConsent('all');
    const put = (id: number, age: number) => window.localStorage.setItem(`listing_draft:${id}`, JSON.stringify({ savedAt: Date.now() - age, fields: { make: 'BMW' } }));
    put(1, 7 * DAY - 1);
    put(2, 7 * DAY);
    window.localStorage.setItem('listing_draft:3', '{');
    window.localStorage.setItem('listing_draft:4', '{"savedAt":9999999999999}');
    window.localStorage.setItem('other', '{');
    expect([1, 2, 3, 4].map((id) => draft.readListingDraft(id) !== null)).toEqual([true, false, false, false]);
    draft.purgeOldListingDrafts();
    expect(Object.keys(window.localStorage).sort()).toEqual(['cookie_consent', 'listing_draft:1', 'other']);
  });
  it('a blocked or full storage is not an error', async () => {
    const draft = await load();
    consent.setConsent('all');
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('full'); });
    expect(() => draft.saveListingDraft(1, { make: 'BMW' })).not.toThrow();
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => { throw new Error('blocked'); });
    window.localStorage.setItem = window.localStorage.setItem.bind(window.localStorage);
    expect(() => draft.clearListingDraft(1)).not.toThrow();
    const read = Storage.prototype.getItem;
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(function get(this: Storage, key: string) {
      if (key.startsWith('listing_draft')) throw new Error('blocked');
      return read.call(this, key);
    });
    expect(draft.readListingDraft(1)).toBeNull();
    expect(() => draft.purgeOldListingDrafts()).not.toThrow();
  });
});

describe('where a request came from', () => {
  const referrer = (value: string) => vi.spyOn(document, 'referrer', 'get').mockReturnValue(value);
  const visit = (path: string) => window.history.replaceState(null, '', path);
  it('the first page, the other site and the tags of the link', async () => {
    const { captureAttribution, getAttribution } = await import('./attribution');
    expect(getAttribution()).toEqual({});
    referrer('https://google.com/search?q=secret');
    visit('/prigon/bmw?utm_source=fb&utm_medium= cpc &utm_campaign=<b>&utm_content=&utm_term=x');
    captureAttribution();
    const first = { entry_page_url: '/prigon/bmw', referrer: 'https://google.com', utm: { source: 'fb', medium: 'cpc' } };
    expect(getAttribution()).toEqual(first);
    visit('/ua');
    captureAttribution();
    expect(getAttribution()).toEqual(first);
    visit('/ua?utm_source=tg');
    captureAttribution();
    expect(getAttribution()).toEqual({ ...first, utm: { source: 'tg' } });
  });
  it('own pages and a broken address are not a source', async () => {
    const { captureAttribution, getAttribution } = await import('./attribution');
    for (const from of ['', `${window.location.origin}/ua`, 'not a url']) {
      window.sessionStorage.clear();
      referrer(from);
      captureAttribution();
      expect(getAttribution()).toEqual({ entry_page_url: '/' });
    }
  });
  it.each([['a'.repeat(100), true], ['a'.repeat(101), false], ['Київ_1.2-3', true], ['a b', false], ['a/b', false]])('the tag %s', async (tag, kept) => {
    const { captureAttribution, getAttribution } = await import('./attribution');
    visit(`/?utm_source=${encodeURIComponent(tag)}`);
    captureAttribution();
    expect(getAttribution().utm).toEqual(kept ? { source: tag } : undefined);
  });
  it('broken or blocked storage: the form works without a source', async () => {
    const { captureAttribution, getAttribution } = await import('./attribution');
    for (const raw of ['{', 'null', '5', '{"utm":{},"referrer":""}']) {
      window.sessionStorage.setItem('afy:attribution', raw);
      expect(getAttribution()).toEqual({});
    }
    block();
    expect(() => captureAttribution()).not.toThrow();
    expect(getAttribution()).toEqual({});
  });
});

it('a message for the next page, and «back» inside the site', async () => {
  const { FLASH_KEY, setFlash } = await import('./deletion');
  setFlash('Готово');
  expect(window.sessionStorage.getItem(FLASH_KEY)).toBe('Готово');
  const nav = await import('./nav-history');
  const from = vi.spyOn(document, 'referrer', 'get').mockReturnValue('');
  const length = vi.spyOn(window.history, 'length', 'get').mockReturnValue(2);
  expect(nav.hasSiteHistory()).toBe(false);
  from.mockReturnValue(`${window.location.origin}/ua`);
  expect(nav.hasSiteHistory()).toBe(true);
  from.mockReturnValue(`${window.location.origin}.evil.example/`);
  expect(nav.hasSiteHistory()).toBe(false);
  from.mockReturnValue(`${window.location.origin}/ua`);
  length.mockReturnValue(1);
  expect(nav.hasSiteHistory()).toBe(false);
  nav.markNavigated();
  expect(nav.hasSiteHistory()).toBe(true);
  vi.stubGlobal('navigation', { canGoBack: false });
  expect(nav.hasSiteHistory()).toBe(false);
  block();
  expect(() => setFlash('x')).not.toThrow();
});
