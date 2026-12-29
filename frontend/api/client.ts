/**
 * Client requests to the API (task 1.4).
 *
 * - The session is only httpOnly cookies `access`/`refresh`; JS does not see or store any tokens.
 * - Unsafe methods send X-CSRFToken (lib/csrf.ts).
 * - Refresh — one promise for all parallel 401s in a tab (single-flight) and a Web Lock
 *   between tabs: otherwise two tabs send the same refresh, the second gets 401
 *   and the backend clears the cookies that were just set for the first one.
 * - 401 does not redirect: an ApiError with status 401 is thrown and the `auth:expired` event
 *   fires (AuthContext resets user). Only protected pages lead to /login (useRequireAuth).
 */
import { getCsrfToken } from '@/lib/csrf';
import { hasSessionHint } from '@/lib/session-hint';

import { API_URL as API } from '@/lib/config';
const REFRESH_PATH = '/api/v1/auth/token/refresh/';
// 401 from login/logout is a real answer (wrong password, session already gone), not an expired access.
const NO_REFRESH_PATHS = new Set(['/api/v1/auth/token/', REFRESH_PATH, '/api/v1/auth/token/logout/']);
const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

export const AUTH_EXPIRED_EVENT = 'auth:expired';
// Session refreshed: server components rendered with an expired access should be re-rendered.
export const AUTH_REFRESHED_EVENT = 'auth:refreshed';

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(status: number, data: unknown) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    super(typeof detail === 'string' ? detail : `HTTP ${status}`);
    this.status = status;
    this.data = data;
  }
}

async function send(path: string, options: RequestInit): Promise<Response> {
  const method = (options.method ?? 'GET').toUpperCase();
  const headers = new Headers(options.headers);
  // Content-Type only with a body: on GET it caused an extra CORS preflight (08-Q16).
  const hasJsonBody = options.body != null && !(options.body instanceof FormData);
  if (hasJsonBody && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  if (UNSAFE_METHODS.has(method)) {
    const csrf = await getCsrfToken();
    if (csrf) headers.set('X-CSRFToken', csrf);
  }
  return fetch(`${API}${path}`, { ...options, method, headers, credentials: 'include' });
}

// ok — session refreshed; expired — refresh rejected (401), no session;
// error — 429/5xx/network: the session may still be alive, so we do not drop it.
type RefreshResult = 'ok' | 'expired' | 'error';

let refreshing: Promise<RefreshResult> | null = null;
// Session "generation" number: grows after each successful refresh. If a 401 arrived
// for a request sent before the last refresh, it is enough to just repeat the request.
let sessionEpoch = 0;

async function doRefresh(): Promise<RefreshResult> {
  try {
    const res = await send(REFRESH_PATH, { method: 'POST' });
    if (res.ok) return 'ok';
    return res.status === 401 ? 'expired' : 'error';
  } catch {
    return 'error';
  }
}

function refreshSession(): Promise<RefreshResult> {
  if (!refreshing) {
    const locks = typeof navigator !== 'undefined' ? navigator.locks : undefined;
    const run = locks ? locks.request('auth-refresh', doRefresh) : doRefresh();
    refreshing = run
      .then((result) => {
        if (result === 'ok') {
          sessionEpoch += 1;
          emit(AUTH_REFRESHED_EVENT);
        }
        return result;
      })
      .finally(() => { refreshing = null; });
  }
  return refreshing;
}

function emit(name: string) {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(name));
}

async function toError(res: Response): Promise<ApiError> {
  const data = await res.json().catch(() => ({}));
  return new ApiError(res.status, data);
}

async function request(path: string, options: RequestInit = {}): Promise<Response> {
  const epoch = sessionEpoch;
  const res = await send(path, options);
  if (res.status !== 401 || NO_REFRESH_PATHS.has(path)) return res;
  if (epoch !== sessionEpoch) return send(path, options);
  // No session marker — a guest: there is no refresh cookie either, so refresh is pointless.
  if (!hasSessionHint()) {
    emit(AUTH_EXPIRED_EVENT);
    return res;
  }

  const result = await refreshSession();
  if (result === 'ok') return send(path, options);
  if (result === 'error') return res;
  // Refresh rejected. One retry: another tab may already have updated the cookie.
  const retry = await send(path, options);
  if (retry.status === 401) emit(AUTH_EXPIRED_EVENT);
  return retry;
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await request(path, options);
  if (!res.ok) throw await toError(res);
  // 201 and 200 may come without a body too: a saved request must not look like a lost connection.
  const body = await res.text();
  return (body ? JSON.parse(body) : undefined) as T;
}

/** A file the server builds (CSV): through the same session and refresh as any other request. */
export async function apiBlob(path: string, options: RequestInit = {}): Promise<Blob> {
  const res = await request(path, options);
  if (!res.ok) throw await toError(res);
  return res.blob();
}

export function apiGet<T>(path: string) {
  return apiFetch<T>(path);
}

export function apiPost<T>(path: string, body?: unknown, headers?: Record<string, string>) {
  return apiFetch<T>(path, {
    method: 'POST', body: body === undefined ? undefined : JSON.stringify(body), ...(headers ? { headers } : {}),
  });
}

export function apiPut<T>(path: string, body: unknown) {
  return apiFetch<T>(path, { method: 'PUT', body: JSON.stringify(body) });
}

export function apiPatch<T>(path: string, body: unknown) {
  return apiFetch<T>(path, { method: 'PATCH', body: JSON.stringify(body) });
}

export function apiDelete<T = void>(path: string) {
  return apiFetch<T>(path, { method: 'DELETE' });
}

export function apiUpload<T>(path: string, formData: FormData): Promise<T> {
  // The browser sets Content-Type with the boundary itself — send() does not touch it for FormData.
  return apiFetch<T>(path, { method: 'POST', body: formData });
}
