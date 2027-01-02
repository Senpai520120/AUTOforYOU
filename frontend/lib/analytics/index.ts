import { hasAnalyticsConsent } from '@/lib/consent';
import { cloudflare } from './cloudflare';
import { EVENTS, sanitizeParams, type EventName } from './events';
import { ga4 } from './ga4';
import { posthog } from './posthog';
import type { AnalyticsProvider, PublicAnalytics } from './types';

export type { PublicAnalytics, EventParams, AnalyticsProvider } from './types';
export type { EventName } from './events';

const PROVIDERS: AnalyticsProvider[] = [ga4, posthog, cloudflare];

// provider key -> the ID with which it is currently loaded
const loaded = new Map<string, string>();

/**
 * Bring the loaded providers into line with the IDs from the settings and the current consent.
 * Called on each change of consent and after the settings are received. Idempotent.
 */
export function syncProviders(analytics: PublicAnalytics | null | undefined): void {
  if (typeof window === 'undefined') return;
  const consent = hasAnalyticsConsent();
  for (const p of PROVIDERS) {
    try {
      const raw = analytics?.[p.settingKey];
      const id = typeof raw === 'string' && p.isValidId(raw) ? raw : '';
      const want = !!id && (!p.requiresConsent || consent);
      const have = loaded.get(p.key);
      if (have && (!want || have !== id)) {
        p.unload();
        loaded.delete(p.key);
      }
      // Withdrawn while the provider was not loaded (no settings, no ID): its traces must go too.
      if (p.requiresConsent && !consent) p.purge?.();
      if (want && !loaded.has(p.key)) {
        p.load(id);
        loaded.set(p.key, id);
      }
    } catch {
      // Analytics must not break the site.
    }
  }
}

/** A page view on a route change: the address without query. Without consent it does nothing. */
export function trackPageView(): void {
  if (typeof window === 'undefined' || !hasAnalyticsConsent()) return;
  for (const p of PROVIDERS) {
    if (!p.requiresConsent || !loaded.has(p.key)) continue;
    try {
      p.pageView?.();
    } catch {
      // ignore
    }
  }
}

/**
 * The single point for sending events. Without consent it does nothing and does not accumulate a queue.
 * Parameters are filtered: only the `source` category from the list passes.
 */
export function trackEvent(name: EventName, params?: unknown): void {
  if (typeof window === 'undefined' || !hasAnalyticsConsent()) return;
  const event = EVENTS[name];
  if (!event) return;
  const clean = sanitizeParams(params);
  for (const p of PROVIDERS) {
    if (!p.requiresConsent || !loaded.has(p.key)) continue;
    try {
      p.track(event, clean);
    } catch {
      // ignore
    }
  }
}
