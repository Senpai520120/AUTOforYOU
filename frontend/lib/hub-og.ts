/** The social card of a hub page (9.9): names and figures only, never a photo of somebody's ad. */
import { isC2CEnabled } from '@/lib/c2c';
import { formatUsd } from '@/lib/format';
import { carName, decodeParams, getHub, type HubParams } from '@/lib/hubs';
import { CATALOG_LABEL } from '@/lib/labels';
import { brandCard, itemCard, ITEM_CACHE, notFoundResponse } from '@/lib/og-card';

export async function hubCard(params: HubParams): Promise<Response> {
  if (!(await isC2CEnabled())) return notFoundResponse();
  const result = await getHub(decodeParams(params));
  if (result.status === 'notfound') return notFoundResponse();
  if (result.status === 'error') return brandCard(undefined, undefined, ITEM_CACHE);
  const { hub } = result;
  const title = [carName(hub), hub.city?.name].filter(Boolean).join(', ');
  if (hub.price_usd_min === null) return brandCard(title, CATALOG_LABEL, ITEM_CACHE);
  return itemCard({ title, price: `орієнтовно від ${formatUsd(hub.price_usd_min, 0)}`, label: CATALOG_LABEL });
}
