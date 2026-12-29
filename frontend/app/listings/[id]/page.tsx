import { notFound, permanentRedirect } from 'next/navigation';
import type { Metadata } from 'next';
import ListingDetail from '@/components/listings/ListingDetail';
import type { Listing } from '@/lib/types';
import { buildMetadata } from '@/lib/seo';
import { isModuleEnabled, requireModule } from '@/lib/site-settings';
import { listingSlug } from '@/lib/utils';
import { serverFind } from '@/lib/server-api';
import JsonLd from '@/components/seo/JsonLd';
import MastersLinks from '@/components/services/MastersLinks';
import { lotListingLd } from '@/lib/jsonld';
import { formatNumber } from '@/lib/format';

const getListing = (id: number) => serverFind<Listing>(`/api/v1/listings/${id}/`, 300);

type Props = { params: Promise<{ id: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { id: rawId } = await params;
  // Support slug format "123-toyota-camry-2020" — parse numeric prefix
  const id = parseInt(rawId, 10);
  if (isNaN(id)) return { title: 'Оголошення не знайдено' };

  // Lot module disabled: the metadata does not reveal lot data.
  if (!(await isModuleEnabled('lots'))) return { title: 'Оголошення не знайдено' };
  const listing = await getListing(id).catch(() => null);
  if (!listing) return { title: 'Оголошення не знайдено' };

  const v = listing.vehicle_detail;
  const title = `${v.year} ${v.make} ${v.model} — ${formatNumber(listing.price)} ${listing.currency}`;
  const description = `${v.make} ${v.model} ${v.year}, ${(v.engine_cc / 1000).toFixed(1)}л, ${v.fuel_type === 'petrol' ? 'бензин' : v.fuel_type === 'diesel' ? 'дизель' : v.fuel_type}. Купити авто з США: аукціон ${v.source_auction.toUpperCase()}, доставка під ключ в Україну.`;

  // Single canonical URL — slug format (11-Q2). og:image is provided by opengraph-image.tsx (a generated card
  // without Copart/IAAI photos: photo mode Q8 = off; partner/auction require shareable_images from 2.11).
  return buildMetadata({
    title,
    description,
    path: `/listings/${listingSlug(listing)}`,
    ownImage: true,
    noindex: listing.is_demo || listing.availability !== 'active',
  });
}

export default async function ListingDetailPage({ params }: Props) {
  const { id: rawId } = await params;
  const id = parseInt(rawId, 10);
  if (isNaN(id)) notFound();

  // Module frozen — 404, not a redirect (the layout does the same but renders in parallel).
  await requireModule('lots');
  const listing = await getListing(id);
  if (!listing) notFound();

  // Non-canonical addresses (/listings/42, /listings/42-junk) → 308 to the slug URL.
  const canonical = listingSlug(listing);
  if (rawId !== canonical) permanentRedirect(`/listings/${canonical}`);

  const ld = lotListingLd(listing);
  return (
    <>
      {ld && <JsonLd data={ld} />}
      <ListingDetail listing={listing} />
      <MastersLinks className="" />
    </>
  );
}
