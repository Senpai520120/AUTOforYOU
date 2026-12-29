import type { Metadata } from 'next';
import ListingFilters from '@/components/listings/ListingFilters';
import SaveSearchButton from '@/components/local/SaveSearchButton';
import ListingsGrid from './ListingsGrid';
import WholesaleHint from './WholesaleHint';
import { LOTS_LABEL } from '@/lib/labels';
import { buildMetadata, hasFilters } from '@/lib/seo';
import { fetchPaginated, type SearchParams } from '@/lib/server-api';
import type { Listing, PaginatedResponse } from '@/lib/types';

export const dynamic = 'force-dynamic';

/** Canonical — base path without query; pages with filters are not indexed (task 6.3). */
export async function generateMetadata({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}): Promise<Metadata> {
  const params = await searchParams;
  return buildMetadata({
    title: LOTS_LABEL,
    description:
      'Каталог автомобілів з аукціонів США Copart та IAAI. Фільтри за статусом, типом палива, ціною. В наявності та в дорозі.',
    // Decision 6.3a: the catalog canonical is always /listings (without query); pagination pages are indexed,
    // with filters — noindex.
    // A page beyond the range shows the first one (fetchPaginated) — the canonical /listings covers it.
    path: '/listings',
    noindex: hasFilters(params),
  });
}

/** Must match ListingFilterSerializer (listings/serializers.py) plus ordering from DRF. */
const LISTING_FILTERS = [
  'status', 'fuel_type', 'min_price', 'max_price', 'currency', 'make', 'model', 'year_min', 'year_max',
  'source_auction', 'damage', 'search', 'ordering', 'page',
] as const;

export default async function ListingsPage({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  const params = await searchParams;
  const { data, page } = await fetchPaginated<PaginatedResponse<Listing>>(
    '/api/v1/listings/', params, LISTING_FILTERS,
  );

  return (
    <div>
      <h1 className="text-2xl font-medium text-foreground mb-6">{LOTS_LABEL}</h1>

      <WholesaleHint />

      <ListingFilters />
      <div className="mt-3 flex justify-end empty:hidden">
        <SaveSearchButton kind="lot" />
      </div>

      <div className="mt-6">
        <ListingsGrid data={data} params={params} page={page} />
      </div>
    </div>
  );
}
