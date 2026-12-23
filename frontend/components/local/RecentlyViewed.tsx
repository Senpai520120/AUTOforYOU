'use client';
import { useEffect, useState, useSyncExternalStore } from 'react';
import { localApi } from '@/api/local';
import LocalListingCard from '@/components/local/LocalListingCard';
import { clearRecentlyViewed, hasAnalyticsConsent, subscribeConsent } from '@/lib/consent';
import { forgetViewed, readRecentlyViewed, rememberViewed } from '@/lib/recently-viewed';
import type { LocalListing } from '@/lib/types';

// one row of cards
const SHOWN = 4;

/** The ads still for sale, in the visitor's order. A missing one is dropped from the history; a failed
 * request drops nothing. */
async function loadAvailable(ids: number[]): Promise<LocalListing[]> {
  if (ids.length === 0) return [];
  try {
    const { results } = await localApi.byIds(ids);
    const found = new Map(results.map((l) => [l.id, l]));
    return ids.flatMap((id) => {
      const listing = found.get(id);
      if (!listing) forgetViewed(id);
      return listing ? [listing] : [];
    });
  } catch {
    return [];
  }
}

/** `skip`: ids already on the page (the current ad is left out anyway). A card must not appear twice. */
export default function RecentlyViewed({ current, skip }: { current: LocalListing; skip: number[] }) {
  const [listings, setListings] = useState<LocalListing[]>([]);
  const skipKey = [current.id, ...skip].join(',');
  const isActive = current.status === 'active';
  // «Прийняти всі» is still in force (same rule as for analytics)
  const allowed = useSyncExternalStore(subscribeConsent, hasAnalyticsConsent, () => false);

  useEffect(() => {
    // asked again here: during hydration `allowed` is still the server's `false` and must not erase anything
    if (!hasAnalyticsConsent()) {
      clearRecentlyViewed();
      return;
    }
    // hydration pass: the effect runs again with the real value, a request now would be sent twice
    if (!allowed) return;
    let cancelled = false;
    const skipped = new Set(skipKey.split(',').map(Number));
    const ids = readRecentlyViewed().filter((id) => !skipped.has(id));
    // read first, so that the current ad does not push an older one out of the row
    if (isActive) rememberViewed(current.id);
    else forgetViewed(current.id);
    loadAvailable(ids).then((found) => {
      if (!cancelled) setListings(found.slice(0, SHOWN));
    });
    return () => { cancelled = true; };
  }, [allowed, current.id, isActive, skipKey]);

  if (!allowed || listings.length === 0) return null;
  return (
    <section className="mt-8" aria-labelledby="recently-viewed-heading" data-testid="recently-viewed">
      <h2 id="recently-viewed-heading" className="mb-3 text-lg font-medium text-foreground">Ви переглядали</h2>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {listings.map((l) => <LocalListingCard key={l.id} listing={l} />)}
      </div>
    </section>
  );
}
