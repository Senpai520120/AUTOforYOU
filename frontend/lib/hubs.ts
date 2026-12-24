/**
 * Search landing pages of the private catalogue (9.9): addresses, the API request and the texts made of its facts.
 *
 * /ua/cars/<make>, /ua/cars/<make>/<model>, /ua/cities/<region>/<city>/<make>. The city pages have a prefix of
 * their own: a city slug is unique only inside a region, and «city» is also a model name.
 */
import { cache } from 'react';
import { INTERNAL_API_URL, internalHeaders } from '@/lib/config.server';
import { formatUsd } from '@/lib/format';
import { SERVER_FETCH_TIMEOUT_MS } from '@/lib/server-api';

interface HubName { id: number; slug: string; name: string }
export interface HubModelLink { slug: string; name: string; count: number }
export interface HubCityLink extends HubModelLink { region_slug: string; region_name: string }

export interface Hub {
  make: HubName;
  model: HubName | null;
  city: (HubName & { region: number; region_slug: string; region_name: string }) | null;
  count: number;
  indexable: boolean;
  /** Decimal strings from the stored USD price of the ads; null when no ad has one. */
  price_usd_min: string | null;
  price_usd_max: string | null;
  year_min: number | null;
  year_max: number | null;
  models: HubModelLink[];
  cities: HubCityLink[];
}

export interface HubAddress { make: string; model: string | null; region: string | null; city: string | null }

/** The URL parts of a page: what was asked for, or the canonical slugs. */
export interface HubParams { make: string; model?: string; region?: string; city?: string }

export function hubPath({ make, model, region, city }: HubParams): string {
  const e = encodeURIComponent;
  if (region && city) return `/ua/cities/${e(region)}/${e(city)}/${e(make)}`;
  return model ? `/ua/cars/${e(make)}/${e(model)}` : `/ua/cars/${e(make)}`;
}

export const canonicalParams = (hub: Hub): HubParams => ({
  make: hub.make.slug, model: hub.model?.slug, region: hub.city?.region_slug, city: hub.city?.slug,
});

/** Next hands non-latin segments over percent-encoded; a broken sequence stays as it is (and is not found). */
export function decodeParams<T extends HubParams>(params: T): T {
  return Object.fromEntries(Object.entries(params).map(([key, value]) => {
    try {
      return [key, decodeURIComponent(value as string)];
    } catch {
      return [key, value];
    }
  })) as T;
}

export type HubResult = { status: 'ok'; hub: Hub } | { status: 'notfound' } | { status: 'error' };

/** One request per render for the metadata, the page and the card. A switched-off catalogue answers 404. */
const fetchHub = cache(async (query: string): Promise<HubResult> => {
  try {
    const res = await fetch(`${INTERNAL_API_URL}/api/v1/local/hub/?${query}`, {
      headers: internalHeaders(),
      next: { revalidate: 60 },
      signal: AbortSignal.timeout(SERVER_FETCH_TIMEOUT_MS),
    });
    // 400: a part the API refuses (too long) is an address that does not exist.
    if (res.status === 404 || res.status === 400) return { status: 'notfound' };
    if (!res.ok) return { status: 'error' };
    return { status: 'ok', hub: (await res.json()) as Hub };
  } catch {
    return { status: 'error' };
  }
});

export function getHub(params: HubParams): Promise<HubResult> {
  const entries = Object.entries(params).filter((entry): entry is [string, string] => Boolean(entry[1]));
  return fetchHub(new URLSearchParams(entries).toString());
}

/** «Toyota» or «Toyota Camry». */
export const carName = (hub: Hub) => [hub.make.name, hub.model?.name].filter(Boolean).join(' ');

/** The city with its region, which tells namesakes apart. */
const cityPlace = (city: NonNullable<Hub['city']>) =>
  city.region_name === city.name ? city.name : `${city.name}, ${city.region_name}`;

export const hubHeading = (hub: Hub) =>
  hub.city ? `Авто ${hub.make.name}: ${hub.city.name}` : `Купити ${carName(hub)} в Україні`;

export const hubTitle = (hub: Hub) =>
  hub.city ? `Авто ${hub.make.name}: ${cityPlace(hub.city)}` : hubHeading(hub);

const range = (low: string, high: string) => (low === high ? low : `${low}–${high}`);

/** Sentences made only of the figures of the database. Worded so that no name has to be declined. */
export function hubText(hub: Hub): string {
  const subject = [carName(hub), hub.city && cityPlace(hub.city)].filter(Boolean).join(', ');
  if (hub.count === 0) return `${subject}: активних оголошень зараз немає.`;
  const sentences = [`${subject}: активних оголошень у каталозі — ${hub.count}.`];
  if (hub.year_min !== null && hub.year_max !== null) {
    const years = range(String(hub.year_min), String(hub.year_max));
    sentences.push(`${hub.year_min === hub.year_max ? 'Рік' : 'Роки'} випуску: ${years}.`);
  }
  if (hub.price_usd_min !== null && hub.price_usd_max !== null) {
    const prices = range(formatUsd(hub.price_usd_min, 0), formatUsd(hub.price_usd_max, 0));
    sentences.push(`Ціни: орієнтовно ${prices} (долари США).`);
  }
  return sentences.join(' ');
}

/** The ads of the page, as the catalogue API filters them; also the query of the catalogue link. */
export function hubFilters(hub: Hub): string {
  const query = new URLSearchParams({ make_id: String(hub.make.id) });
  if (hub.model) query.set('model_id', String(hub.model.id));
  if (hub.city) {
    query.set('region', String(hub.city.region));
    query.set('city', String(hub.city.id));
  }
  return query.toString();
}
