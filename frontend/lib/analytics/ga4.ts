import type { AnalyticsProvider, EventParams } from './types';

const ID_RE = /^G-[A-Z0-9]{4,20}$/;
const SCRIPT_ATTR = 'data-afy-analytics';

type GaWindow = Window & {
  dataLayer?: unknown[];
  gtag?: (...args: unknown[]) => void;
  [key: string]: unknown;
};

let currentId = '';
// gtag.js stays in memory after loading even without <script>: on re-consent it is not recreated.
let initialized = false;
let lastPath = '';
let prevPath = '';

/** Addresses in GA — only origin + pathname: the query carries tokens, dialog ids and search queries. */
export function cleanLocation(): string {
  return window.location.origin + window.location.pathname;
}

/** Referrer without query and hash; a foreign or broken address is reduced to origin + pathname, or ''. */
export function cleanReferrer(): string {
  if (prevPath) return window.location.origin + prevPath;
  try {
    const u = new URL(document.referrer);
    return u.origin + u.pathname;
  } catch {
    return '';
  }
}

function pageView(force: boolean): void {
  const w = window as unknown as GaWindow;
  if (typeof w.gtag !== 'function') return;
  const path = window.location.pathname;
  if (!force && path === lastPath) return;
  if (lastPath) prevPath = lastPath;
  lastPath = path;
  const params = { page_location: cleanLocation(), page_referrer: cleanReferrer() };
  w.gtag('set', params);
  w.gtag('event', 'page_view', params);
}


/** Removes the cookies with a matching name on the host and the parent domains. */
export function deleteCookies(matches: (name: string) => boolean): void {
  const names = document.cookie
    .split(';')
    .map((c) => c.split('=')[0].trim())
    .filter(matches);
  if (!names.length) return;
  const parts = window.location.hostname.split('.');
  const domains: string[] = [''];
  for (let i = 0; i < parts.length - 1; i++) domains.push(`; domain=${parts.slice(i).join('.')}`);
  for (const name of names) {
    for (const d of domains) {
      document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/${d}`;
    }
  }
}

/** The GA cookies: _ga, _ga_*, _gid, _gat*. */
export function deleteGaCookies(): void {
  deleteCookies((n) => n === '_ga' || n === '_gid' || n.startsWith('_ga_') || n.startsWith('_gat'));
}

export const ga4: AnalyticsProvider = {
  key: 'ga4',
  requiresConsent: true,
  settingKey: 'ga4_id',
  isValidId: (id) => ID_RE.test(id),

  load(id) {
    if (!ID_RE.test(id)) return;
    const w = window as unknown as GaWindow;
    currentId = id;
    w[`ga-disable-${id}`] = false;
    if (initialized && typeof w.gtag === 'function') {
      // Re-consent: gtag.js is already in memory; we only lift the ban and resume measurement.
      w.gtag('consent', 'update', { analytics_storage: 'granted' });
      pageView(true);
      return;
    }
    initialized = true;
    w.dataLayer = w.dataLayer || [];
    // gtag.js reads precisely the arguments object, so an arrow function does not fit here.
    w.gtag = function gtag() {
      // eslint-disable-next-line prefer-rest-params
      (w.dataLayer as unknown[]).push(arguments);
    };
    // Consent Mode: measurement only; advertising and personalization are forbidden.
    w.gtag('consent', 'default', {
      ad_storage: 'denied',
      ad_user_data: 'denied',
      ad_personalization: 'denied',
      analytics_storage: 'granted',
    });
    w.gtag('js', new Date());
    w.gtag('config', id, {
      send_page_view: false, // we send page_view ourselves, with the address without query
      page_location: cleanLocation(),
      page_referrer: cleanReferrer(),
      allow_google_signals: false,
      allow_ad_personalization_signals: false,
    });
    pageView(true);
    const s = document.createElement('script');
    s.async = true;
    s.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(id)}`;
    s.setAttribute(SCRIPT_ATTR, 'ga4');
    s.onerror = () => {};
    document.head.appendChild(s);
  },

  unload() {
    const w = window as unknown as GaWindow;
    // First tell GA that storage is forbidden, then remove the cookies.
    if (typeof w.gtag === 'function') w.gtag('consent', 'update', { analytics_storage: 'denied' });
    if (currentId) w[`ga-disable-${currentId}`] = true;
    document.querySelectorAll(`script[${SCRIPT_ATTR}="ga4"]`).forEach((n) => n.remove());
    deleteGaCookies();
  },

  purge: deleteGaCookies,

  track(event: string, params: EventParams) {
    const w = window as unknown as GaWindow;
    if (typeof w.gtag === 'function') w.gtag('event', event, { ...params, page_location: cleanLocation() });
  },

  pageView() {
    pageView(false);
  },
};
