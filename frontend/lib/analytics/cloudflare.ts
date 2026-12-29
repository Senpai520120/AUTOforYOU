import type { AnalyticsProvider } from './types';

const TOKEN_RE = /^[A-Za-z0-9]{16,64}$/;
const SCRIPT_ATTR = 'data-afy-analytics';

/**
 * Cloudflare Web Analytics: no cookies and no localStorage, sends no separate events
 * (only page views), so it does not need consent.
 */
export const cloudflare: AnalyticsProvider = {
  key: 'cloudflare_analytics',
  requiresConsent: false,
  settingKey: 'cloudflare_token',
  isValidId: (id) => TOKEN_RE.test(id),

  load(token) {
    if (!TOKEN_RE.test(token)) return;
    const s = document.createElement('script');
    s.defer = true;
    s.src = 'https://static.cloudflareinsights.com/beacon.min.js';
    s.setAttribute('data-cf-beacon', JSON.stringify({ token }));
    s.setAttribute(SCRIPT_ATTR, 'cloudflare');
    s.onerror = () => {};
    document.head.appendChild(s);
  },

  unload() {
    document.querySelectorAll(`script[${SCRIPT_ATTR}="cloudflare"]`).forEach((n) => n.remove());
  },

  track() {
    // No events: only automatic page views.
  },
};
