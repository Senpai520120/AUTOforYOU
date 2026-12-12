import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import LocalListingDetail from './LocalListingDetail';
import { LocalListing } from '@/lib/types';
import { buildMetadata } from '@/lib/seo';
import { isC2CEnabled } from '@/lib/c2c';
import { INTERNAL_API_URL, internalHeaders } from '@/lib/config.server';
import { publicMedia } from '@/lib/server-api';
import JsonLd from '@/components/seo/JsonLd';
import { localListingLd } from '@/lib/jsonld';

const API = INTERNAL_API_URL;

async function getListing(id: string): Promise<LocalListing | null> {
  // Не число — нічого не питаємо в API (як sellers/[id]).
  if (!/^\d{1,10}$/.test(id)) return null;
  try {
    const res = await fetch(`${API}/api/v1/local/listings/${id}/`, { headers: internalHeaders(), next: { revalidate: 60 } });
    if (!res.ok) return null;
    return publicMedia(await res.json());
  } catch {
    return null;
  }
}

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const { id } = await params;
  // Розділ вимкнено або оголошення не публічне: метадані без даних. og:image дає opengraph-image.tsx.
  if (!(await isC2CEnabled())) return { title: 'Оголошення не знайдено' };
  const listing = await getListing(id);
  if (!listing || !['active', 'sold'].includes(listing.status)) return { title: 'Оголошення не знайдено' };
  const price = Number(listing.price).toLocaleString('uk-UA');
  return buildMetadata({
    title: `${listing.make} ${listing.model} ${listing.year} — ${price} ${listing.currency}`,
    description: listing.description || `${listing.make} ${listing.model} ${listing.year}, ${listing.mileage_km} км · ${listing.city_name}`,
    path: `/local/${listing.id}`,
    ownImage: true,
  });
}

export default async function LocalListingPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const listing = await getListing(id);
  // Same gate as generateMetadata: only active/sold are public, and only with C2C enabled.
  if (!listing || !['active', 'sold'].includes(listing.status) || !(await isC2CEnabled())) notFound();
  const ld = localListingLd(listing);
  return (
    <>
      {ld && <JsonLd data={ld} />}
      <LocalListingDetail listing={listing} />
    </>
  );
}
