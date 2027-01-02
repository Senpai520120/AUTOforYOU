import type { CaptureResult, PostHog, PostHogConfig } from 'posthog-js/dist/module.slim.no-external';
import { deleteCookies } from './ga4';
import type { AnalyticsProvider, EventParams } from './types';

const KEY_RE = /^phc_[A-Za-z0-9]{20,64}$/;
const STORAGE_RE = /^(__)?ph_/;
/** Path segments that are secrets or identify a person's record; query and hash are cut anyway. */
const SECRET_PATHS: [RegExp, string][] = [
  [/^(\/unsubscribe\/)[^/]+/, '$1:token'],
  [/^(\/me\/payments\/)[^/]+/, '$1:id'],
  [/^(\/broker\/leads\/)[^/]+/, '$1:id'],
  [/^(\/local\/)[^/]+(?=\/edit)/, '$1:id'],
  [/^(\/me\/local-listings\/)(?!import(\/|$))[^/]+/, '$1:id'],
];
/**
 * What an event may carry: visits, clicks, sessions, the device and browser, our `source`. Everything else
 * (campaign and click ids, search words, page titles) does not leave, including what a new SDK version adds.
 */
const PROPERTIES = new Set([
  'token', 'distinct_id', '$device_id', '$session_id', '$window_id', '$pageview_id', '$insert_id', '$time', '$lib', '$lib_version',
  '$is_identified', '$process_person_profile',
  '$current_url', '$host', '$pathname', '$referrer', '$referring_domain', '$prev_pageview_pathname', '$prev_pageview_duration',
  '$session_entry_url', '$session_entry_host', '$session_entry_pathname', '$session_entry_referrer', '$session_entry_referring_domain',
  '$event_type', '$ce_version', '$elements', '$elements_chain', '$external_click_url',
  '$browser', '$browser_version', '$browser_language', '$browser_language_prefix', '$os', '$os_version', '$device', '$device_type',
  '$raw_user_agent', '$screen_width', '$screen_height', '$viewport_width', '$viewport_height', '$timezone', '$timezone_offset',
  'source',
]);

// The SDK is imported only after the consent, so it is not in the first bundle.
let client: PostHog | null = null;
let clientKey = '';
// The key that may send now; '' after the consent is withdrawn, even while the SDK is still loading.
let activeKey = '';
let lastPath = '';

function cleanPath(path: string): string {
  return SECRET_PATHS.reduce((out, [re, to]) => out.replace(re, to), path);
}

function cleanUrl(value: string): string {
  try {
    const u = new URL(value, window.location.href);
    return u.origin + cleanPath(u.pathname);
  } catch {
    return '';
  }
}

/** A clicked link: a foreign one may hold a phone or a user name in its path; tel: and mailto: are dropped. */
function cleanHref(value: string): string {
  try {
    const u = new URL(value, window.location.href);
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return '';
    return u.origin === window.location.origin ? u.origin + cleanPath(u.pathname) : u.origin;
  } catch {
    return '';
  }
}

/** Addresses are recognized by the value as well as by the name, wherever they are. */
function clean(value: unknown, key = ''): unknown {
  if (typeof value === 'string') {
    if (key === '$elements_chain') return value.replace(/(href=")((?:\\.|[^"\\])*)"/g, (_, attr, href) => `${attr}${cleanHref(href)}"`);
    if (/href|external_click/i.test(key)) return cleanHref(value);
    if (/^https?:\/\//i.test(value)) return cleanUrl(value);
    return value.startsWith('/') ? cleanPath(value.split(/[?#]/)[0]) : value;
  }
  if (Array.isArray(value)) return value.map((item) => clean(item, key));
  if (value?.constructor !== Object) return value;
  return Object.fromEntries(Object.entries(value as object).map(([name, item]) => [name, clean(item, name)]));
}

function beforeSend(event: CaptureResult | null): CaptureResult | null {
  if (!event || !activeKey) return null;
  // Person properties are dropped whole: nobody is identified.
  const { uuid, event: name, timestamp, properties } = event;
  const allowed = Object.fromEntries(Object.entries(properties).filter(([property]) => PROPERTIES.has(property)));
  return { uuid, event: name, timestamp, properties: clean(allowed) as CaptureResult['properties'] };
}

const CONFIG: Partial<PostHogConfig> = {
  api_host: 'https://eu.i.posthog.com',
  ui_host: 'https://eu.posthog.com',
  // Only clicks, without any text or attribute of the page.
  autocapture: { dom_event_allowlist: ['click'], capture_copied_text: false },
  mask_all_text: true,
  mask_all_element_attributes: true,
  capture_pageview: false, // we send it ourselves, once per path
  capture_pageleave: false,
  capture_performance: false,
  capture_heatmaps: false,
  capture_dead_clicks: false,
  capture_exceptions: false,
  rageclick: false,
  disable_scroll_properties: true,
  disable_session_recording: true,
  disable_surveys: true,
  disable_product_tours: true,
  disable_conversations: true,
  disable_web_experiments: true,
  advanced_disable_flags: true,
  advanced_disable_feature_flags: true,
  disable_external_dependency_loading: true,
  save_campaign_params: false,
  // What the SDK keeps in the browser: no hash, secret and campaign query values masked. It still keeps the
  // referrer and search words of the visitor's own browser there (no option); they are not sent.
  // The referrer stays in the events as $session_entry_referrer.
  save_referrer: false,
  disable_capture_url_hashes: true,
  mask_personal_data_properties: true,
  custom_personal_data_properties: ['token', 'uid', 'search', 'conv', 'utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term'],
  request_batching: false, // nothing waits in a queue that would be sent after the consent is withdrawn
  person_profiles: 'identified_only',
  respect_dnt: true,
  persistence: 'localStorage', // a cookie would be sent to our server with every request
  // Opted out unless opted in here: removing the SDK's own consent flag must not resume sending.
  opt_out_capturing_by_default: true,
  opt_out_persistence_by_default: true,
  before_send: beforeSend,
};

function pageView(force: boolean): void {
  if (!client || !activeKey) return;
  const path = window.location.pathname;
  if (!force && path === lastPath) return;
  lastPath = path;
  client.capture('$pageview');
}

function start(ph: PostHog): void {
  ph.opt_in_capturing({ captureEventName: false });
  pageView(true);
}

async function init(key: string): Promise<void> {
  const [{ default: posthog }, { AnalyticsExtensions }] = await Promise.all([
    import('posthog-js/dist/module.slim.no-external'),
    import('posthog-js/dist/extension-bundles'),
  ]);
  if (client || activeKey !== key) return;
  posthog.init(key, { ...CONFIG, __extensionClasses: { autocapture: AnalyticsExtensions.autocapture } });
  client = posthog;
  clientKey = key;
  start(posthog);
}

function clearStorage(): void {
  for (const storage of [window.localStorage, window.sessionStorage]) {
    Object.keys(storage).filter((name) => STORAGE_RE.test(name)).forEach((name) => storage.removeItem(name));
  }
  deleteCookies((name) => STORAGE_RE.test(name));
}

export const posthog: AnalyticsProvider = {
  key: 'posthog',
  requiresConsent: true,
  settingKey: 'posthog_key',
  isValidId: (id) => KEY_RE.test(id),

  load(key) {
    if (!KEY_RE.test(key)) return;
    activeKey = key;
    if (!client) {
      // A blocked or failed chunk = no analytics.
      init(key).catch(() => {});
    } else if (clientKey === key) {
      // The SDK cannot change its key; with the same one a new visitor id is taken before sending again.
      client.reset(true);
      start(client);
    } else {
      activeKey = '';
    }
  },

  unload() {
    activeKey = '';
    client?.opt_out_capturing();
    clearStorage();
  },

  purge: clearStorage,

  track(event: string, params: EventParams) {
    client?.capture(event, { ...params });
  },

  pageView() {
    pageView(false);
  },
};
