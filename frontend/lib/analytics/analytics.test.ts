import { beforeEach, describe, expect, it, vi } from 'vitest';
import { EVENTS, sanitizeParams } from './events';

type Analytics = typeof import('./index');
let analytics: Analytics;
let consent: typeof import('@/lib/consent');
const w = window as unknown as Record<string, unknown> & { dataLayer?: IArguments[] };
const scripts = (name: string) => document.querySelectorAll<HTMLScriptElement>(`script[data-afy-analytics="${name}"]`);
/** Everything said to Google so far, as plain arrays. */
const said = () => (w.dataLayer ?? []).map((args) => Array.from(args));
const views = () => said().filter(([kind, name]) => kind === 'event' && name === 'page_view').map(([, , params]) => params);
const GA = { ga4_id: 'G-TEST1234' };
const CF = { cloudflare_token: 'a'.repeat(32) };

beforeEach(async () => {
  vi.resetModules();
  document.head.innerHTML = '';
  window.localStorage.clear();
  for (const key of ['dataLayer', 'gtag', 'ga-disable-G-TEST1234', 'ga-disable-G-OTHER123']) delete w[key];
  window.history.replaceState(null, '', '/ua?token=secret#x');
  analytics = await import('./index');
  consent = await import('@/lib/consent');
});

it('only a known category leaves the site', () => {
  expect(sanitizeParams({ source: 'landing', email: 'a@x.test' })).toEqual({ source: 'landing' });
  for (const source of ['calculator', 'listing', 'landing', 'register', 'home', 'local_listing', 'ad_landing']) expect(sanitizeParams({ source })).toEqual({ source });
  for (const params of [{ source: 'a@x.test' }, { source: 5 }, {}, null, undefined, 'landing']) expect(sanitizeParams(params)).toEqual({});
});

describe('Google Analytics', () => {
  it('nothing is loaded or sent without the consent', () => {
    analytics.syncProviders(GA);
    analytics.trackEvent('sign_up');
    analytics.trackPageView();
    expect([scripts('ga4').length, w.dataLayer]).toEqual([0, undefined]);
    consent.setConsent('necessary');
    analytics.syncProviders(GA);
    expect(scripts('ga4')).toHaveLength(0);
  });

  it('with it: measuring only, addresses without the query', () => {
    vi.spyOn(document, 'referrer', 'get').mockReturnValue('https://google.com/search?q=secret');
    consent.setConsent('all');
    analytics.syncProviders(GA);
    analytics.syncProviders(GA);
    const [script] = scripts('ga4');
    expect(scripts('ga4')).toHaveLength(1);
    expect([script.src, script.async]).toEqual(['https://www.googletagmanager.com/gtag/js?id=G-TEST1234', true]);
    const page = { page_location: 'http://localhost/ua', page_referrer: 'https://google.com/search' };
    expect(said()).toEqual([
      ['consent', 'default', { ad_storage: 'denied', ad_user_data: 'denied', ad_personalization: 'denied', analytics_storage: 'granted' }], ['js', expect.any(Date)],
      ['config', 'G-TEST1234', { send_page_view: false, ...page, allow_google_signals: false, allow_ad_personalization_signals: false }], ['set', page], ['event', 'page_view', page],
    ]);
    analytics.trackEvent('lead_submit', { source: 'landing', phone: '+380' });
    expect(said().at(-1)).toEqual(['event', EVENTS.lead_submit, { source: 'landing', page_location: 'http://localhost/ua' }]);
    expect(JSON.stringify(said())).not.toMatch(/secret|380/);
  });

  it('a move to another page is counted once, from the previous one', () => {
    consent.setConsent('all');
    analytics.syncProviders(GA);
    window.history.replaceState(null, '', '/prigon?x=1');
    analytics.trackPageView();
    window.history.replaceState(null, '', '/prigon?x=2');
    analytics.trackPageView();
    expect(views()).toEqual([
      { page_location: 'http://localhost/ua', page_referrer: '' }, { page_location: 'http://localhost/prigon', page_referrer: 'http://localhost/ua' },
    ]);
  });

  it('taking the consent back stops it and removes its cookies, giving it again goes on', () => {
    consent.setConsent('all');
    analytics.syncProviders(GA);
    for (const name of ['_ga', '_ga_TEST', '_gid', '_gat_x', 'other', 'x_ga']) document.cookie = `${name}=1; path=/`;
    consent.setConsent('necessary');
    analytics.syncProviders(GA);
    expect(said().at(-1)).toEqual(['consent', 'update', { analytics_storage: 'denied' }]);
    expect([w['ga-disable-G-TEST1234'], scripts('ga4').length]).toEqual([true, 0]);
    expect(document.cookie.split('; ').map((c) => c.split('=')[0]).filter((n) => /_g|other/.test(n)).sort()).toEqual(['other', 'x_ga']);
    const before = said().length;
    analytics.trackEvent('sign_up');
    analytics.trackPageView();
    expect(said()).toHaveLength(before);
    consent.setConsent('all');
    analytics.trackEvent('sign_up');
    expect(said()).toHaveLength(before);
    analytics.syncProviders(GA);
    expect(said().slice(before).map(([a, b]) => [a, b])).toEqual([['consent', 'update'], ['set', expect.anything()], ['event', 'page_view']]);
    expect(said()[before][2]).toEqual({ analytics_storage: 'granted' });
    expect(w['ga-disable-G-TEST1234']).toBe(false);
  });

  it('without the consent the cookies of an earlier visit go, though nothing was loaded', () => {
    document.cookie = '_ga=1; path=/';
    analytics.syncProviders(null);
    expect(document.cookie.split('; ')).not.toContain('_ga=1');
  });

  it('another id replaces the first one; a wrong or removed id switches it off', () => {
    consent.setConsent('all');
    analytics.syncProviders(GA);
    analytics.syncProviders({ ga4_id: 'G-OTHER123' });
    expect([w['ga-disable-G-TEST1234'], w['ga-disable-G-OTHER123']]).toEqual([true, false]);
    for (const wrong of [null, undefined, {}, { ga4_id: 'UA-1' }, { ga4_id: 'G-1"><script>' }, { ga4_id: 'xG-TEST1234' }, { ga4_id: 'G-ABC' }]) {
      analytics.syncProviders({ ga4_id: 'G-OTHER123' });
      analytics.syncProviders(wrong);
      expect(w['ga-disable-G-OTHER123'], JSON.stringify(wrong)).toBe(true);
    }
  });

  it('its own mistake never breaks the page', () => {
    consent.setConsent('all');
    analytics.syncProviders(GA);
    w.gtag = () => { throw new Error('blocked'); };
    window.history.replaceState(null, '', '/x');
    expect(() => { analytics.trackEvent('sign_up'); analytics.trackPageView(); analytics.syncProviders(null); }).not.toThrow();
    expect(() => analytics.trackEvent('unknown' as 'sign_up')).not.toThrow();
  });

  it('direct calls with a wrong id or before loading do nothing', async () => {
    const { ga4 } = await import('./ga4');
    const { cloudflare } = await import('./cloudflare');
    ga4.load('x');
    cloudflare.load('x');
    ga4.track('sign_up', {});
    ga4.pageView!();
    ga4.unload();
    expect([document.head.innerHTML, w.dataLayer]).toEqual(['', undefined]);
    expect(Object.keys(w).filter((key) => key.startsWith('ga-disable'))).toEqual([]);
  });

  it('its cookies of a wider domain are removed as well', async () => {
    const { deleteGaCookies } = await import('./ga4');
    const written: string[] = [];
    vi.spyOn(document, 'cookie', 'get').mockReturnValue('_ga=1; other=2');
    vi.spyOn(document, 'cookie', 'set').mockImplementation((value) => { written.push(value); });
    vi.stubGlobal('location', { hostname: 'www.site.example' });
    deleteGaCookies();
    const gone = '_ga=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
    expect(written).toEqual([gone, `${gone}; domain=www.site.example`, `${gone}; domain=site.example`]);
  });
});

it('Cloudflare works without cookies, so without the consent too', () => {
  analytics.syncProviders(CF);
  const [script] = scripts('cloudflare');
  expect([script.src, script.defer, script.getAttribute('data-cf-beacon')]).toEqual(['https://static.cloudflareinsights.com/beacon.min.js', true, JSON.stringify({ token: 'a'.repeat(32) })]);
  consent.setConsent('all');
  analytics.trackEvent('sign_up');
  analytics.trackPageView();
  analytics.syncProviders({ cloudflare_token: 'short' });
  expect(scripts('cloudflare')).toHaveLength(0);
  for (const token of ['a'.repeat(15), 'a'.repeat(65), `${'a'.repeat(20)}!`, `!${'a'.repeat(20)}`]) {
    analytics.syncProviders({ cloudflare_token: token });
    expect(scripts('cloudflare')).toHaveLength(0);
  }
});

it('the consent is checked at the moment of sending, not only at loading', () => {
  consent.setConsent('all');
  analytics.syncProviders(GA);
  const before = said().length;
  consent.setConsent('necessary');
  window.history.replaceState(null, '', '/other');
  analytics.trackEvent('sign_up');
  analytics.trackPageView();
  expect(said()).toHaveLength(before);
});
