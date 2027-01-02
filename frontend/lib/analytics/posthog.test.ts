import { beforeEach, describe, expect, it, vi } from 'vitest';

const sdk = vi.hoisted(() => ({
  imports: 0,
  init: vi.fn(), capture: vi.fn(), reset: vi.fn(), opt_in_capturing: vi.fn(), opt_out_capturing: vi.fn(),
}));

const KEY = `phc_${'a'.repeat(30)}`;
const ON = { posthog_key: KEY };
const ORIGIN = window.location.origin;
let analytics: typeof import('./index');
let consent: typeof import('@/lib/consent');

/** The dynamic import has finished and init() has gone on. */
const settle = () => vi.dynamicImportSettled();
const config = () => sdk.init.mock.calls[0][1];
const sent = () => sdk.capture.mock.calls.map(([name]) => name);

async function accept(settings: object = ON) {
  consent.setConsent('all');
  analytics.syncProviders(settings);
  await settle();
}

function withdraw() {
  consent.setConsent('necessary');
  analytics.syncProviders(ON);
}

const OWN_KEYS = [`ph_${KEY}_posthog`, `__ph_opt_in_out_${KEY}`, `ph_${KEY}_window_id`];

function fillStorage() {
  for (const name of [...OWN_KEYS, 'other', 'graph_view']) {
    window.localStorage.setItem(name, '1');
    window.sessionStorage.setItem(name, '1');
    document.cookie = `${name}=1; path=/`;
  }
}

beforeEach(async () => {
  vi.resetModules();
  vi.clearAllMocks();
  sdk.imports = 0;
  // doMock, not mock: the factory must run again for each test, so that an import can be counted.
  vi.doMock('posthog-js/dist/module.slim.no-external', () => { sdk.imports += 1; return { default: sdk }; });
  vi.doMock('posthog-js/dist/extension-bundles', () => ({ AnalyticsExtensions: { autocapture: 'autocapture', heatmaps: 'heatmaps' } }));
  window.localStorage.clear();
  window.sessionStorage.clear();
  for (const cookie of document.cookie.split('; ')) document.cookie = `${cookie.split('=')[0]}=; max-age=0; path=/`;
  window.history.replaceState(null, '', '/ua?token=secret#x');
  analytics = await import('./index');
  consent = await import('@/lib/consent');
});

describe('PostHog', () => {
  it('is not even imported without the consent or a proper key', async () => {
    analytics.syncProviders(ON);
    consent.setConsent('necessary');
    analytics.syncProviders(ON);
    consent.setConsent('all');
    for (const wrong of [{}, { posthog_key: 'phc_short' }, { posthog_key: `phx_${'a'.repeat(30)}` }, { posthog_key: `${KEY}"` }, { posthog_key: `x${KEY}` }]) analytics.syncProviders(wrong);
    await settle();
    expect([sdk.imports, sdk.init.mock.calls.length]).toEqual([0, 0]);
  });

  it('is started once after the consent, collecting nothing of the page', async () => {
    await accept();
    await accept();
    expect([sdk.imports, sdk.init.mock.calls.length, sdk.init.mock.calls[0][0]]).toEqual([1, 1, KEY]);
    expect(config()).toMatchObject({
      api_host: 'https://eu.i.posthog.com', ui_host: 'https://eu.posthog.com',
      autocapture: { dom_event_allowlist: ['click'], capture_copied_text: false }, mask_all_text: true, mask_all_element_attributes: true,
      capture_pageview: false, capture_pageleave: false, capture_heatmaps: false, capture_dead_clicks: false, capture_exceptions: false,
      disable_session_recording: true, disable_surveys: true, disable_web_experiments: true, advanced_disable_flags: true,
      disable_external_dependency_loading: true, person_profiles: 'identified_only', respect_dnt: true, opt_out_capturing_by_default: true,
      persistence: 'localStorage', request_batching: false, save_campaign_params: false, save_referrer: false,
      disable_capture_url_hashes: true, mask_personal_data_properties: true, custom_personal_data_properties: ['token', 'uid', 'search', 'conv', 'utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term'],
    });
    expect(config().__extensionClasses).toEqual({ autocapture: 'autocapture' });
    expect(sdk.opt_in_capturing).toHaveBeenCalledWith({ captureEventName: false });
    expect(sent()).toEqual(['$pageview']);
  });

  it('counts a page once and sends the funnel events with their category only', async () => {
    await accept();
    analytics.trackPageView();
    window.history.replaceState(null, '', '/prigon?x=1');
    analytics.trackPageView();
    window.history.replaceState(null, '', '/prigon?x=2');
    analytics.trackPageView();
    analytics.trackEvent('lead_submit', { source: 'landing', phone: '+380' });
    expect(sent()).toEqual(['$pageview', '$pageview', expect.any(String)]);
    expect(sdk.capture.mock.calls.at(-1)![1]).toEqual({ source: 'landing' });
  });

  it('cuts queries, hashes, secrets and foreign link paths out of every event', async () => {
    await accept();
    const clean = config().before_send;
    const timestamp = new Date();
    const event = clean({
      event: '$autocapture', timestamp,
      properties: {
        $current_url: `${ORIGIN}/unsubscribe/SECRET?a=1#b`, $pathname: '/me/payments/ORDER-1', $referrer: 'https://google.com/search?q=secret',
        $session_entry_pathname: '/broker/leads/42', $session_entry_referrer: '$direct', token: KEY,
        $external_click_url: 'https://wa.me/380501234567',
        $elements: [{ tag_name: 'a', attr__href: '/me/messages?conv=7' }, { attr__href: 'tel:+380501234567' }, { attr__href: 'https://t.me/someone' }, { attr__href: 'unsubscribe/SECRET' }, { attr__href: '/local/15/edit' }, { attr__href: '/local/15' }, { attr__href: '/me/local-listings/15/stats' }, { attr__href: '/me/local-listings/import' }],
        $elements_chain: 'a:href="tel:+380501234567"nth-child="1";a:attr__href="/l/x?utm=secret"href="https://t.me/someone"',
      },
      $set_once: { $initial_current_url: `${ORIGIN}/calculator?vin=SECRET` },
    });
    expect(event.timestamp).toBe(timestamp);
    expect(event.properties).toEqual({
      $current_url: `${ORIGIN}/unsubscribe/:token`, $pathname: '/me/payments/:id', $referrer: 'https://google.com/search',
      $session_entry_pathname: '/broker/leads/:id', $session_entry_referrer: '$direct', token: KEY,
      $external_click_url: 'https://wa.me',
      $elements: [{ tag_name: 'a', attr__href: `${ORIGIN}/me/messages` }, { attr__href: '' }, { attr__href: 'https://t.me' }, { attr__href: `${ORIGIN}/unsubscribe/:token` }, { attr__href: `${ORIGIN}/local/:id/edit` }, { attr__href: `${ORIGIN}/local/15` }, { attr__href: `${ORIGIN}/me/local-listings/:id/stats` }, { attr__href: `${ORIGIN}/me/local-listings/import` }],
      $elements_chain: `a:href=""nth-child="1";a:attr__href="${ORIGIN}/l/x"href="https://t.me"`,
    });
    expect(event.$set_once).toBeUndefined();
    expect(clean(null)).toBeNull();
  });

  it('campaign ids, search words and titles of a visit from an ad or a search are not sent', async () => {
    await accept();
    const leak = 'LEAK';
    const event = config().before_send({
      event: '$pageview', uuid: 'u', $set: { email: leak }, $set_once: { $initial_gclid: leak },
      properties: {
        utm_source: leak, utm_campaign: leak, gclid: leak, fbclid: leak, ph_keyword: leak, $search_engine: leak, title: leak, $set: { name: leak },
        $session_entry_utm_source: leak, $session_entry_gclid: leak, $session_entry_fbclid: leak, $session_entry_ph_keyword: leak,
        $referrer: `https://www.google.com/search?q=${leak}`, $referring_domain: 'www.google.com',
        $current_url: `${ORIGIN}/?utm_source=${leak}&gclid=${leak}#${leak}`, source: 'home', distinct_id: 'id', $browser: 'Chrome',
      },
    });
    expect(event).toEqual({
      event: '$pageview', uuid: 'u',
      properties: { $referrer: 'https://www.google.com/search', $referring_domain: 'www.google.com', $current_url: `${ORIGIN}/`, source: 'home', distinct_id: 'id', $browser: 'Chrome' },
    });
    expect(JSON.stringify(event)).not.toContain(leak);
  });

  it('without the consent the keys of an earlier visit go, though nothing was loaded', () => {
    for (const settings of [null, {}, ON]) {
      fillStorage();
      analytics.syncProviders(settings);
      expect(Object.keys(window.localStorage).sort(), JSON.stringify(settings)).toEqual(['graph_view', 'other']);
      expect(Object.keys(window.sessionStorage).sort()).toEqual(['graph_view', 'other']);
      expect(document.cookie.split('; ').map((c) => c.split('=')[0]).sort()).toEqual(['graph_view', 'other']);
    }
    consent.setConsent('all');
    fillStorage();
    analytics.syncProviders(null);
    expect(window.localStorage.getItem(OWN_KEYS[0])).toBe('1');
  });

  it('taking the consent back stops it and removes what it stored', async () => {
    await accept();
    fillStorage();
    withdraw();
    expect(sdk.opt_out_capturing).toHaveBeenCalled();
    expect(Object.keys(window.localStorage).filter((k) => k !== 'cookie_consent').sort()).toEqual(['graph_view', 'other']);
    expect(Object.keys(window.sessionStorage).sort()).toEqual(['graph_view', 'other']);
    expect(document.cookie.split('; ').map((c) => c.split('=')[0]).sort()).toEqual(['graph_view', 'other']);
    // A click on the page still reaches the SDK's own listener: nothing of it may leave.
    expect(config().before_send({ event: '$autocapture', properties: {} })).toBeNull();
    sdk.capture.mockClear();
    analytics.trackEvent('sign_up');
    analytics.trackPageView();
    expect(sdk.capture).not.toHaveBeenCalled();
  });

  it('taking it back while the SDK is still loading means it never starts', async () => {
    consent.setConsent('all');
    analytics.syncProviders(ON);
    withdraw();
    await settle();
    expect([sdk.imports, sdk.init.mock.calls.length, sdk.capture.mock.calls.length]).toEqual([1, 0, 0]);
    await accept();
    expect([sdk.init.mock.calls.length, sent()]).toEqual([1, ['$pageview']]);
  });

  it('a consent given again resumes it with a new visitor id', async () => {
    await accept();
    withdraw();
    vi.clearAllMocks();
    await accept();
    expect(sdk.init).not.toHaveBeenCalled();
    expect(sdk.reset).toHaveBeenCalledWith(true);
    expect(sdk.reset.mock.invocationCallOrder[0]).toBeLessThan(sdk.opt_in_capturing.mock.invocationCallOrder[0]);
    expect(sent()).toEqual(['$pageview']);
  });

  it('another key in the same page does not keep sending to the first one', async () => {
    await accept();
    sdk.capture.mockClear();
    await accept({ posthog_key: `phc_${'b'.repeat(30)}` });
    analytics.trackEvent('sign_up');
    expect([sdk.init.mock.calls.length, sdk.capture.mock.calls.length]).toEqual([1, 1]);
  });
});
