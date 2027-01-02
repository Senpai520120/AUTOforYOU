/**
 * Server requests to the API — for rendering pages on the server.
 *
 * serverGet — anonymous and cached: it returns exactly what an unauthenticated
 * visitor and a search robot see (public pages, SEO).
 *
 * serverGetAuthed — on behalf of the visitor: it passes his httpOnly `access` cookie
 * to the API (task 1.4). Without cache, only for pages with force-dynamic.
 *
 * INTERNAL_API_URL is set in Docker (http://backend:8000).
 */
import { API_UNAVAILABLE_DIGEST } from './api-unavailable';
import { cache } from 'react';
import { INTERNAL_API_URL as apiUrl, internalHeaders } from '@/lib/config.server';
import { API_URL } from '@/lib/config';

const INTERNAL_MEDIA = `${apiUrl}/media/`;
const PUBLIC_MEDIA = `${API_URL.replace(/\/+$/, '')}/media/`;

/**
 * Replaces the internal media address with the public one (task 10.3).
 *
 * Django builds the absolute photo URL from the request's Host. The request from the Next server goes to
 * http://backend:8000, so the photos in the response have an address the browser cannot open,
 * and /_next/image answers 400. Photos from S3/R2 have their own domain and do not change.
 */
export function publicMedia<T>(data: T): T {
  if (data == null || INTERNAL_MEDIA === PUBLIC_MEDIA) return data;
  const json = JSON.stringify(data);
  if (!json.includes(INTERNAL_MEDIA)) return data;
  return JSON.parse(json.split(INTERNAL_MEDIA).join(PUBLIC_MEDIA)) as T;
}

export type SearchParams = Record<string, string | string[] | undefined>;

/**
 * Builds the query string only from the allowed keys.
 *
 * The whitelist is deliberate: without it any parameter from the address bar
 * would go into the request to the API as is.
 */
export function buildQuery(params: SearchParams, allowed: readonly string[]): string {
  const p = new URLSearchParams();
  for (const key of allowed) {
    const raw = params[key];
    const value = Array.isArray(raw) ? raw[0] : raw;
    if (value !== undefined && value !== '') p.set(key, value);
  }
  const query = p.toString();
  return query ? `?${query}` : '';
}

/**
 * Timeout of the server request to the API (task 10.16). The single place: a slow backend must not hang
 * the page rendering. Timeout = a network failure: serverGet returns null, and the page shows
 * ErrorState/fallback.
 */
export const SERVER_FETCH_TIMEOUT_MS = 5000;

/**
 * One request per (path, revalidate) within a render. Manually, because fetch with `signal` (which is needed
 * for the
 * timeout) is not memoized by Next: without React.cache the layout and the page would make two identical
 * requests.
 */
const fetchAnswer = cache(async (path: string, revalidate: number): Promise<{ status: number | null; data: unknown }> => {
  try {
    const res = await fetch(`${apiUrl}${path}`, {
      headers: internalHeaders(),
      next: { revalidate },
      signal: AbortSignal.timeout(SERVER_FETCH_TIMEOUT_MS),
    });
    return { status: res.status, data: res.ok ? await res.json() : null };
  } catch {
    return { status: null, data: null }; // network, timeout (TimeoutError), non-JSON
  }
});

/** Returns null instead of an exception: the page must render even without the API. */
export async function serverGet<T>(path: string, revalidate = 60): Promise<T | null> {
  const { data } = await fetchAnswer(path, revalidate);
  return data == null ? null : publicMedia(data as T);
}

/** The API did not answer. A page that throws it shows app/error.tsx with a retry instead of «not found». */
export class ApiUnavailableError extends Error {
  /** Next keeps a digest that is already set, so the error page can tell this failure from a crash. */
  readonly digest = API_UNAVAILABLE_DIGEST;
  constructor() {
    super('The API did not answer');
    this.name = 'ApiUnavailableError';
  }
}

/**
 * For a page of one record: null only when the API says there is none (404). Any other failure throws, so an outage
 * tells neither a visitor nor a search robot that the record is gone. Metadata has to catch it.
 */
export async function serverFind<T>(path: string, revalidate = 60): Promise<T | null> {
  const { status, data } = await fetchAnswer(path, revalidate);
  if (data != null) return publicMedia(data as T);
  if (status === 404) return null;
  throw new ApiUnavailableError();
}

const ACCESS_COOKIE = 'access';

/**
 * GET on behalf of the current visitor. null — guest, expired access or an API failure.
 *
 * - Only the `access` cookie goes to the API (the other browser cookies are not needed by the backend).
 *   The cookie domain does not matter: the Cookie header is assembled manually, so it
 *   works through INTERNAL_API_URL=http://backend:8000 too.
 * - cache: 'no-store' — one user's response does not get into another user's cache.
 *   The page calling this function must be `export const dynamic = 'force-dynamic'`.
 * - Limitation: the refresh cookie has Path=/api/v1/auth/ and does not reach the Next server,
 *   so an expired access cannot be refreshed here. The page renders anonymously, and the client
 *   does the refresh (api/client) and calls router.refresh().
 */
export async function serverGetAuthed<T>(path: string): Promise<T | null> {
  try {
    // Dynamic import: the module is imported by components that do not need next/headers.
    const { cookies } = await import('next/headers');
    const access = (await cookies()).get(ACCESS_COOKIE)?.value;
    // JWT is base64url and dots; any other value is not substituted into the header.
    if (!access || !/^[\w.-]+$/.test(access)) return null;
    const res = await fetch(`${apiUrl}${path}`, {
      headers: internalHeaders({ Cookie: `${ACCESS_COOKIE}=${access}` }),
      cache: 'no-store',
      signal: AbortSignal.timeout(SERVER_FETCH_TIMEOUT_MS),
    });
    if (!res.ok) return null;
    return publicMedia((await res.json()) as T);
  } catch {
    return null;
  }
}

/** ?page= → an integer ≥ 1; abc, 0, -1, 1.5 give 1. */
export function pageNumber(params: SearchParams): number {
  const raw = params.page;
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (value === undefined || !/^\d{1,6}$/.test(value)) return 1;
  return Math.max(1, Number(value));
}

/**
 * Page numbers for pagination: the first, the last, and a window of ±2 around the current one; `null` — «…».
 */
export function pageWindow(current: number, total: number, radius = 2): (number | null)[] {
  const pages: (number | null)[] = [];
  let prev = 0;
  for (let p = 1; p <= total; p++) {
    if (p === 1 || p === total || Math.abs(p - current) <= radius) {
      if (p - prev > 1) pages.push(null);
      pages.push(p);
      prev = p;
    }
  }
  return pages;
}

/**
 * A list with ?page=: if there is no page beyond the range (DRF 404 → null),
 * it returns the first one, not «failed to load».
 */
export async function fetchPaginated<T>(
  basePath: string,
  params: SearchParams,
  allowed: readonly string[],
): Promise<{ data: T | null; page: number }> {
  let page = pageNumber(params);
  const query = (p: number) => buildQuery({ ...params, page: p > 1 ? String(p) : undefined }, allowed);
  let data = await serverGet<T>(`${basePath}${query(page)}`);
  if (data === null && page > 1) {
    page = 1;
    data = await serverGet<T>(`${basePath}${query(1)}`);
  }
  return { data, page };
}

/** A link to the same page with a different page value. */
export function pageHref(basePath: string, params: SearchParams, page: number): string {
  const p = new URLSearchParams();
  for (const [key, raw] of Object.entries(params)) {
    const value = Array.isArray(raw) ? raw[0] : raw;
    if (value !== undefined && value !== '' && key !== 'page') p.set(key, value);
  }
  p.set('page', String(page));
  return `${basePath}?${p.toString()}`;
}
