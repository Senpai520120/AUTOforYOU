import type { Metadata } from 'next';
import { CATALOG_LABEL } from '@/lib/labels';
import Link from 'next/link';
import { Plus, CircleAlert } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { ICON_STROKE } from '@/lib/utils';
import LocalListingFilters from '@/components/local/LocalListingFilters';
import LocalCatalogGrid from './LocalCatalogGrid';
import SaveSearchButton from '@/components/local/SaveSearchButton';
import TopMasters from '@/components/services/TopMasters';
import { getC2CFlags } from '@/lib/c2c';
import { buildMetadata, hasFilters } from '@/lib/seo';
import { INTERNAL_API_URL, internalHeaders } from '@/lib/config.server';
import { buildQuery, fetchPaginated, SERVER_FETCH_TIMEOUT_MS, type SearchParams } from '@/lib/server-api';
import type { LocalCatalogResponse, LocalListing } from '@/lib/types';

// The catalog depends on the query parameters of the filters, so it is rendered on each
// request. The data itself is cached at the fetch level.
export const dynamic = 'force-dynamic';

/** Canonical — base path without query; pages with filters are not indexed (task 6.3). */
export async function generateMetadata({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}): Promise<Metadata> {
  const params = await searchParams;
  return buildMetadata({
    title: CATALOG_LABEL,
    description:
      'Місцеві оголошення про продаж авто по всій Україні. Фільтри за маркою, регіоном, паливом, ціною.',
    // Decision 6.3a: the canonical of /ua is always without query; pagination pages are indexed, with filters —
    // noindex.
    // A page beyond the range shows the first one (fetchPaginated) — the canonical /ua covers it.
    path: '/ua',
    noindex: hasFilters(params),
  });
}

/**
 * Whitelist of filters. It must match what local_listings/filters.py reads —
 * otherwise the parameter will silently do nothing.
 */
const LOCAL_FILTERS = [
  'make_id', 'model_id', 'make', 'model', 'year_min', 'year_max', 'price_min', 'price_max', 'price_currency',
  'fuel_type', 'transmission', 'body_type', 'region', 'city', 'radius_km',
  'mileage_max', 'drive_type', 'color', 'customs_cleared', 'accident', 'imported_from_usa', 'import_origin', 'doors', 'search', 'ordering', 'page',
  'engine_cc_min', 'engine_cc_max', 'with_photos', 'seller_type',
  'was_taxi', 'exchange', 'engine_power_min', 'engine_power_max',
] as const;

const CATALOG_PATH = '/api/v1/local/listings/';

/**
 * The cached list fetch collapses every failure into null. When it fails, ask the API once more (page 1,
 * no cache) to tell «invalid filter params» (400) from «API is down»: they need different messages.
 */
async function isFilterRejected(params: SearchParams): Promise<boolean> {
  try {
    const res = await fetch(`${INTERNAL_API_URL}${CATALOG_PATH}${buildQuery({ ...params, page: undefined }, LOCAL_FILTERS)}`, {
      headers: internalHeaders(),
      cache: 'no-store',
      signal: AbortSignal.timeout(SERVER_FETCH_TIMEOUT_MS),
    });
    return res.status === 400;
  } catch {
    return false;
  }
}

export default async function UaCatalogPage({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  const params = await searchParams;
  const flags = await getC2CFlags();
  const { data, page } = await fetchPaginated<LocalCatalogResponse<LocalListing>>(CATALOG_PATH, params, LOCAL_FILTERS);
  // The backend rejects incorrect parameters (400): we show a hint and «Скинути фільтри» instead of «не вдалося
  // завантажити».
  const filterRejected = data === null && await isFilterRejected(params);

  return (
    <div className="group/catalog">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-6">
        <div>
          <h1 className="text-2xl font-medium text-foreground">{CATALOG_LABEL}</h1>
          <p className="text-sm text-muted-foreground mt-1">Місцеві оголошення від власників</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {/* «Засів» mode: searches and posting are closed (backend: 404 / 403) — there are no buttons for anyone. */}
          {flags.postingEnabled && (
            <>
              <SaveSearchButton />
              {/* Secondary on a buyer's page: the lime fill stays for the header's one primary action. */}
              <Button asChild variant="outline" className="font-medium">
                <Link href="/local/new">
                  <Plus strokeWidth={ICON_STROKE} aria-hidden="true" />
                  Подати оголошення
                </Link>
              </Button>
            </>
          )}
        </div>
      </div>

      {/* no Suspense: it would stream the filters in later, above results that are already being read */}
      <LocalListingFilters ratesDate={data?.price_currency_rates_date ?? null} count={data?.count ?? null} />

      {/* dimmed, not replaced, while the filters wait for new results */}
      <div className="mt-6 transition-opacity group-has-[[data-pending]]/catalog:opacity-50">
        {filterRejected ? (
          <div role="alert" className="flex flex-col items-center justify-center gap-3 py-12 text-center" data-testid="ua-filter-error">
            <p className="flex items-center gap-2 text-destructive">
              <CircleAlert className="size-5 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
              Некоректні параметри фільтра
            </p>
            <Button asChild variant="outline">
              <Link href="/ua">Скинути фільтри</Link>
            </Button>
          </div>
        ) : (
          <LocalCatalogGrid data={data} params={params} page={page} postingEnabled={flags.postingEnabled} />
        )}
      </div>

      <TopMasters cityId={typeof params.city === 'string' ? params.city : undefined} />
    </div>
  );
}
