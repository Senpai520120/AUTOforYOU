import { apiGet } from '@/api/client';
import type { SiteSettings } from '@/lib/types';

/**
 * Shared client request for the public settings (task 10.16).
 * CookieBanner, AnalyticsLoader, PartnerVinLink, useSiteConfig, the request form and the fallback contact
 * each used to make a request. Now there is one shared promise per page.
 *
 * - Success lives for TTL_MS (settings change rarely, and a long SPA session must not stay on an old one).
 * - An error is not cached: the next call tries again.
 * - `force: true` — a fresh request (the «Спробувати ще раз» button).
 */
const TTL_MS = 60_000;

let cached: { promise: Promise<SiteSettings>; at: number } | null = null;

export function fetchSiteSettings(force = false): Promise<SiteSettings> {
  const now = Date.now();
  if (!force && cached && now - cached.at < TTL_MS) return cached.promise;
  const promise = apiGet<SiteSettings>('/api/v1/site-settings/');
  const entry = { promise, at: now };
  cached = entry;
  promise.catch(() => {
    if (cached === entry) cached = null;
  });
  return promise;
}
