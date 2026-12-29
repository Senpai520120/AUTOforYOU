/**
 * Model pages «Пригон з США» (task 2.16): server requests to the public API.
 *
 * The difference between «no page» (404) and «API unavailable» matters: in the first case the page is 404,
 * in the second an honest error, not an empty calculation. The fetch cache — LANDING_REVALIDATE_SECONDS
 * (.env).
 */
import { INTERNAL_API_URL, internalHeaders } from '@/lib/config.server';
import { publicMedia } from '@/lib/server-api';
import type { AdLanding, LandingDetail, LandingListItem, LandingSelectionDetail, LandingSelectionItem } from '@/lib/types';

const DEFAULT_REVALIDATE = 60;

/**
 * How many models are in the «Популярні моделі» block on the home page (an assumption of the executor, task
 * 10.9).
 */
export const POPULAR_LANDINGS_LIMIT = 6;
/** How many models are in the «Схожі моделі» block on a model page. */
export const SIMILAR_LANDINGS_LIMIT = 6;

/** The cache time of the requests in seconds; an invalid value = the default. */
export function landingRevalidate(): number {
  const n = Number(process.env.LANDING_REVALIDATE_SECONDS);
  return Number.isInteger(n) && n >= 0 ? n : DEFAULT_REVALIDATE;
}

export type LandingResult<T = LandingDetail> = { status: 'ok'; data: T } | { status: 'notfound' } | { status: 'error' };

async function getOne<T>(path: string): Promise<LandingResult<T>> {
  try {
    const res = await fetch(`${INTERNAL_API_URL}/api/v1/landings/${path}`, {
      headers: internalHeaders(),
      next: { revalidate: landingRevalidate() },
    });
    if (res.status === 404) return { status: 'notfound' };
    if (!res.ok) return { status: 'error' };
    return { status: 'ok', data: publicMedia((await res.json()) as T) };
  } catch {
    return { status: 'error' };
  }
}

export function getLanding(slug: string): Promise<LandingResult> {
  return getOne<LandingDetail>(`${encodeURIComponent(slug)}/`);
}

export function getAdLanding(slug: string): Promise<LandingResult<AdLanding>> {
  return getOne<AdLanding>(`ad/${encodeURIComponent(slug)}/`);
}

export function getSelection(slug: string): Promise<LandingResult<LandingSelectionDetail>> {
  return getOne<LandingSelectionDetail>(`selections/${encodeURIComponent(slug)}/`);
}

/** Budget and electric pages that have enough models. Empty when there are none or the API is down. */
export async function getSelections(revalidate = landingRevalidate()): Promise<LandingSelectionItem[]> {
  try {
    const res = await fetch(`${INTERNAL_API_URL}/api/v1/landings/selections/`, { headers: internalHeaders(), next: { revalidate } });
    return res.ok ? ((await res.json()) as { results: LandingSelectionItem[] }).results : [];
  } catch {
    return [];
  }
}

export interface LandingHub { intro: string; results: LandingListItem[] }

/** The published pages and the hub intro. null — API unavailable (the sitemap and blocks do not fail). */
export async function getLandingHub(revalidate = landingRevalidate()): Promise<LandingHub | null> {
  try {
    const res = await fetch(`${INTERNAL_API_URL}/api/v1/landings/`, { headers: internalHeaders(), next: { revalidate } });
    if (!res.ok) return null;
    return publicMedia((await res.json()) as LandingHub);
  } catch {
    return null;
  }
}

export async function getLandingList(revalidate = landingRevalidate()): Promise<LandingListItem[] | null> {
  return (await getLandingHub(revalidate))?.results ?? null;
}

/** The model page for the home example: the owner's pick, otherwise the first published one (13.17). */
export async function getHomeExample(list: LandingListItem[] | null): Promise<LandingDetail | null> {
  const item = list?.find((l) => l.is_home_example === true) ?? list?.[0];
  if (!item) return null;
  const result = await getLanding(item.slug);
  return result.status === 'ok' ? result.data : null;
}

/** Slugs of the published pages (per the task: getLandingSlugs). */
export async function getLandingSlugs(): Promise<string[] | null> {
  const list = await getLandingList();
  return list ? list.map((l) => l.slug) : null;
}

/** A request for the calculator with the inputs of the page (the same keys that app/calculator reads). */
export function calculatorHref(inputs: LandingDetail['calculation']['inputs']): string {
  const p = new URLSearchParams();
  const price = Number(inputs.auction_price_usd);
  if (Number.isFinite(price) && price > 0) p.set('auction_price_usd', String(price));
  if (inputs.engine_cc) p.set('engine_cc', String(inputs.engine_cc));
  if (inputs.fuel_type) p.set('fuel_type', inputs.fuel_type);
  if (inputs.vehicle_year) p.set('year', String(inputs.vehicle_year));
  if (inputs.auction) p.set('auction', inputs.auction);
  if (inputs.us_port) p.set('us_port', inputs.us_port);
  for (const key of ['auction_location', 'eu_port', 'battery_capacity_kwh', 'hybrid_engine']) {
    if (inputs[key]) p.set(key, String(inputs[key]));
  }
  const q = p.toString();
  return q ? `/calculator?${q}` : '/calculator';
}

/**
 * There is at least one published page: the «Пригон» item in the header and footer depends on it. API
 * unavailable = none.
 */
export async function hasLandings(): Promise<boolean> {
  const list = await getLandingList();
  return !!list && list.length > 0;
}

/**
 * Similar models: first the same make (case-insensitive), then the rest in the API order;
 * the current page is excluded, no more than limit.
 */
export function similarLandings(
  list: LandingListItem[] | null, currentSlug: string, make: string, limit = SIMILAR_LANDINGS_LIMIT,
): LandingListItem[] {
  if (!list) return [];
  const key = (v: string) => v.trim().toLowerCase();
  const others = list.filter((l) => l.slug !== currentSlug);
  const same = others.filter((l) => key(l.make) === key(make));
  const rest = others.filter((l) => key(l.make) !== key(make));
  return [...same, ...rest].slice(0, Math.max(0, limit));
}
