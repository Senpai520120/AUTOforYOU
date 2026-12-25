/**
 * Сторінки моделей «Пригон з США» (задача 2.16): серверні запити до публічного API.
 *
 * Різниця між «немає сторінки» (404) і «API недоступне» важлива: у першому випадку сторінка 404,
 * у другому чесна помилка, а не порожній розрахунок. Кеш fetch — LANDING_REVALIDATE_SECONDS (.env).
 */
import { INTERNAL_API_URL, internalHeaders } from '@/lib/config.server';
import { publicMedia } from '@/lib/server-api';
import type { AdLanding, LandingDetail, LandingListItem, LandingSelectionDetail, LandingSelectionItem } from '@/lib/types';

const DEFAULT_REVALIDATE = 60;

/** Скільки моделей у блоці «Популярні моделі» на головній (допущення виконавця, задача 10.9). */
export const POPULAR_LANDINGS_LIMIT = 6;
/** Скільки моделей у блоці «Схожі моделі» на сторінці моделі. */
export const SIMILAR_LANDINGS_LIMIT = 6;

/** Час кешу запитів у секундах; некоректне значення = типовий. */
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

/** Опубліковані сторінки й вступ хабу. null — API недоступне (sitemap і блоки не падають). */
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

/** How many cost lines a calculation has: the fixed ones plus the delivery and services that are priced. */
export function costLineCount(b: LandingDetail['calculation']['breakdown']): number {
  const fixed = [
    b.auction_price_usd, b.auction_fee_usd, b.us_land_usd, b.ocean_freight_usd, b.eu_to_ua_usd,
    b.excise_uah, b.duty_uah, b.vat_uah, b.pension_fund_uah,
  ];
  const delivery = b.ua_delivery_pending || b.ua_delivery_usd == null ? 0 : 1;
  const services = b.broker_services_pending ? 0 : b.broker_services?.length ?? 0;
  return fixed.filter((v) => v != null).length + delivery + services;
}

/** Slug-и опублікованих сторінок (за задачею: getLandingSlugs). */
export async function getLandingSlugs(): Promise<string[] | null> {
  const list = await getLandingList();
  return list ? list.map((l) => l.slug) : null;
}

/** Запит на калькулятор з входами сторінки (ті ж ключі, що читає app/calculator). */
export function calculatorHref(inputs: LandingDetail['calculation']['inputs']): string {
  const p = new URLSearchParams();
  const price = Number(inputs.auction_price_usd);
  if (Number.isFinite(price) && price > 0) p.set('auction_price_usd', String(price));
  if (inputs.engine_cc) p.set('engine_cc', String(inputs.engine_cc));
  if (inputs.fuel_type) p.set('fuel_type', inputs.fuel_type);
  if (inputs.vehicle_year) p.set('year', String(inputs.vehicle_year));
  if (inputs.auction) p.set('auction', inputs.auction);
  if (inputs.us_port) p.set('us_port', inputs.us_port);
  const q = p.toString();
  return q ? `/calculator?${q}` : '/calculator';
}

/** Є хоча б одна опублікована сторінка: від цього залежить пункт «Пригон» у шапці й підвалі. API недоступне = немає. */
export async function hasLandings(): Promise<boolean> {
  const list = await getLandingList();
  return !!list && list.length > 0;
}

/**
 * Схожі моделі: спершу та сама марка (без урахування регістру), потім решта в порядку API;
 * поточна сторінка виключена, не більше limit.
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
