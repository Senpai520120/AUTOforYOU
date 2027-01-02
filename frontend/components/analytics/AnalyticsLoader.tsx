'use client';
import { useEffect } from 'react';
import { usePathname } from 'next/navigation';
import { fetchSiteSettings } from '@/lib/site-settings-client';
import { registerLegalVersion, subscribeConsent } from '@/lib/consent';
import { syncProviders, trackPageView, type PublicAnalytics } from '@/lib/analytics';

/**
 * Analytics loader (task 3.5). Renders nothing.
 * IDs are taken from the public settings (backend, .env): changing an ID does not need a frontend rebuild.
 * GA4 and PostHog start only when hasAnalyticsConsent() is true; revoking consent stops them and removes
 * their cookies and storage keys.
 * Cloudflare Web Analytics works without cookies and without consent.
 *
 * Scripts are inserted via the DOM, not <Script>: next/script cannot unload a script
 * after consent is revoked. PostHog is an npm package, imported only when it is switched on.
 */
export default function AnalyticsLoader() {
  const pathname = usePathname();
  // A route change = a new page_view (automatic one is off, because it carries the address with the query).
  useEffect(() => { trackPageView(); }, [pathname]);
  useEffect(() => {
    let alive = true;
    let analytics: PublicAnalytics | null = null;
    const unsubscribe = subscribeConsent(() => syncProviders(analytics));
    // Before the settings: without the consent the traces of an earlier visit go even if the request fails.
    syncProviders(analytics);
    fetchSiteSettings()
      .then((s) => {
        if (!alive) return;
        // The version of the documents is needed by the consent gate: the old «Прийняти всі» does not apply to a new
        // version.
        // We register BEFORE syncProviders, regardless of which request returned first (the banner or this
        // one).
        registerLegalVersion(
          typeof s?.legal_docs_version === 'string' ? s.legal_docs_version : '',
          s?.legal_docs_reconsent_required === true,
        );
        analytics = s?.analytics ?? null;
        syncProviders(analytics);
      })
      .catch(() => {
        // Settings unavailable = no analytics.
      });
    return () => {
      alive = false;
      unsubscribe();
      syncProviders(null);
    };
  }, []);
  return null;
}
