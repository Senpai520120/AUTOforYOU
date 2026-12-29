import { brandCard, ITEM_CACHE, fetchPublicJson, itemCard, notFoundResponse, OG_CONTENT_TYPE, OG_SIZE } from '@/lib/og-card';
import { isModuleEnabled } from '@/lib/site-settings';
import type { Listing } from '@/lib/types';
import { formatNumber } from '@/lib/format';

export const alt = 'Авто з США - AUTOforYOU';
export const size = OG_SIZE;
export const contentType = OG_CONTENT_TYPE;
// Not longer than the lot page itself.
export const revalidate = 60;

/**
 * Lot photo mode (Q8): only `off` here — a card without Copart/IAAI photos.
 * The `partner`/`auction` modes require `shareable_images` (task 2.11); the code does not have it yet.
 */
export default async function Image({ params }: { params: Promise<{ id: string }> }) {
  const { id: rawId } = await params;
  if (!/^\d+(-|$)/.test(rawId)) return notFoundResponse();
  // Lot module disabled: we reveal nothing (same as the page).
  if (!(await isModuleEnabled('lots'))) return notFoundResponse();

  const res = await fetchPublicJson<Listing>(`/api/v1/listings/${parseInt(rawId, 10)}/`);
  if (res.kind === 'missing') return notFoundResponse();
  try {
    if (res.kind === 'error') return await brandCard(undefined, undefined, ITEM_CACHE);
    const l = res.data;
    // No price card for something that is not on offer.
    if (l.is_demo || l.availability !== 'active') return await brandCard(undefined, undefined, ITEM_CACHE);
    const v = l.vehicle_detail;
    return await itemCard({
      title: `${v.make} ${v.model} ${v.year}`,
      price: `${formatNumber(l.price)} ${l.currency}`,
      label: 'Авто з США під ключ',
    });
  } catch {
    return brandCard(undefined, undefined, ITEM_CACHE);
  }
}
