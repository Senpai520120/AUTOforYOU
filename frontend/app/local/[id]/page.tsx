import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import LocalListingDetail from './LocalListingDetail';
import { LocalListing } from '@/lib/types';
import { buildMetadata } from '@/lib/seo';
import { isC2CEnabled, requireC2C } from '@/lib/c2c';
import { serverFind, serverGet, serverGetAuthed } from '@/lib/server-api';
import JsonLd from '@/components/seo/JsonLd';
import { isModuleEnabled } from '@/lib/site-settings';
import MastersLinks from '@/components/services/MastersLinks';
import { localListingLd } from '@/lib/jsonld';
import { cache } from 'react';
import type { PaginatedResponse } from '@/lib/types';
import { formatNumber } from '@/lib/format';
import { PUBLIC_STATUSES } from '@/lib/local-status';

// 4.3 (10-Q8): the page is personal for the owner (own pending/hidden/blocked listing), so it is rendered per request.
export const dynamic = 'force-dynamic';


/**
 * The owner's cookie goes to the API first (serverGetAuthed): the backend shows a non-public listing only to
 * its owner. Everybody else falls back to the anonymous request. revalidate 0: a removed
 * listing must not stay visible for a minute (10-Q18). Deduplicated per render for generateMetadata + page.
 */
const getListing = cache(async (id: string): Promise<LocalListing | null> => {
  // Not a number — we ask nothing from the API (like sellers/[id]).
  if (!/^\d{1,10}$/.test(id)) return null;
  const path = `/api/v1/local/listings/${id}/`;
  return (await serverGetAuthed<LocalListing>(path)) ?? (await serverFind<LocalListing>(path, 0));
});

/**
 * F6: «Схожі оголошення» — active ones of the same brand, without the current one. An API failure = empty
 * block.
 */
async function getSimilar(listing: LocalListing): Promise<LocalListing[]> {
  const qs = new URLSearchParams({ make: listing.make });
  const data = await serverGet<PaginatedResponse<LocalListing>>(`/api/v1/local/listings/?${qs}`, 60);
  return (data?.results ?? []).filter(l => l.id !== listing.id).slice(0, 4);
}

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const { id } = await params;
  // Section disabled or listing not public: metadata without data. og:image is provided by opengraph-image.tsx.
  if (!(await isC2CEnabled())) return { title: 'Оголошення не знайдено' };
  const listing = await getListing(id).catch(() => null);
  if (!listing) return { title: 'Оголошення не знайдено' };
  // Owner preview of a non-public listing: never indexed.
  if (!PUBLIC_STATUSES.includes(listing.status)) return { title: 'Моє оголошення', robots: { index: false, follow: false } };
  const price = formatNumber(listing.price);
  return buildMetadata({
    title: `${listing.make} ${listing.model} ${listing.year} — ${price} ${listing.currency}`,
    description: listing.description || `${listing.make} ${listing.model} ${listing.year}, ${listing.mileage_km} км · ${listing.city_name}`,
    path: `/local/${listing.id}`,
    ownImage: true,
    // F6: the «Sold» page stays indexed until sold_noindex (LOCAL_LISTING_SOLD_NOINDEX_DAYS after the sale).
    noindex: listing.status === 'sold' && Boolean(listing.sold_noindex),
  });
}

export default async function LocalListingPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  await requireC2C();
  const listing = await getListing(id);
  // The API already hides non-public listings from non-owners.
  // deleted is for the admin only; the public page never shows it, even to a moderator.
  if (!listing || listing.status === 'deleted') notFound();
  const isPublic = PUBLIC_STATUSES.includes(listing.status);
  const similar = isPublic ? await getSimilar(listing) : [];
  const ld = isPublic ? localListingLd(listing) : null;
  return (
    <>
      {ld && <JsonLd data={ld} />}
      <LocalListingDetail listing={listing} similar={similar} showImport={await isModuleEnabled('buy_vs_import')}
        showRegistry={await isModuleEnabled('mvs_registry')} showInspection={await isModuleEnabled('service_feed')} />
      {isPublic && <MastersLinks cityId={listing.city} />}
    </>
  );
}
