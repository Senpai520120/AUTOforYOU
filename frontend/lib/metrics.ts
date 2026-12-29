import { API_URL } from '@/lib/config';
/**
 * Client counters without personal data (task 8.7): POST /api/v1/metrics/event/ with one field, key.
 * No cookie and no identifiers, fire-and-forget: errors are swallowed, they do not affect the UX.
 */
const ENDPOINT = '/api/v1/metrics/event/';

export type ClientMetricKey =
  | 'calculator_visit' | 'landing_visit' | 'mobile_bar_click' | 'lead_form_start' | 'lead_submit_error'
  | 'home_visit' | 'home_cta_hero' | 'home_cta_directions' | 'home_cta_models' | 'telegram_click' | 'viber_click';

export function sendMetric(key: ClientMetricKey): void {
  if (typeof window === 'undefined') return;
  const api = API_URL;
  try {
    void fetch(`${api}${ENDPOINT}`, {
      method: 'POST',
      body: JSON.stringify({ key }),
      headers: { 'Content-Type': 'application/json' },
      keepalive: true,
      credentials: 'omit',
    }).catch(() => undefined);
  } catch {
    // the counter must not break the page
  }
}

/** Once per tab (sessionStorage, no cookie). */
function trackVisitOnce(key: ClientMetricKey): void {
  const flag = `metric_${key}`;
  try {
    if (window.sessionStorage.getItem(flag)) return;
    window.sessionStorage.setItem(flag, '1');
  } catch {
    // sessionStorage unavailable (private mode): we count the visit without the flag
  }
  sendMetric(key);
}

export function trackCalculatorVisitOnce(): void {
  trackVisitOnce('calculator_visit');
}

export function trackLandingVisitOnce(): void {
  trackVisitOnce('landing_visit');
}

export function trackHomeVisitOnce(): void {
  trackVisitOnce('home_visit');
}
