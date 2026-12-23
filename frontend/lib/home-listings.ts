import { serverGet } from '@/lib/server-api';
import type { LocalCatalogResponse, LocalListing } from '@/lib/types';

/** Marks listings made by `seed_demo_listings`; they are never presented as real ones. */
const DEMO_PREFIX = '[DEMO]';

export interface HomeListings {
  /** The newest real listings. */
  items: LocalListing[];
  /** How many real listings there are at least. */
  count: number;
  /** false = demo listings are mixed in, so the total is not a number to publish. */
  exact: boolean;
}

/** The first catalog page as the home page may show it. null — the API is down. */
export async function getHomeListings(): Promise<HomeListings | null> {
  const data = await serverGet<LocalCatalogResponse<LocalListing>>('/api/v1/local/listings/');
  if (!data) return null;
  const items = data.results.filter(l => !l.description.startsWith(DEMO_PREFIX));
  const demo = data.results.length - items.length;
  return { items, count: data.count - demo, exact: demo === 0 };
}
