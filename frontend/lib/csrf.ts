/**
 * CSRF token for unsafe requests (task 1.4).
 *
 * The JWT lies in an httpOnly cookie, so the backend checks CSRF on POST/PUT/PATCH/DELETE:
 * the value of the non-httpOnly `csrftoken` cookie must be returned in the X-CSRFToken header.
 * The cookie is read anew each time: after sign-in the backend updates it (rotate_token).
 */
import { API_URL as API } from '@/lib/config';
const CSRF_COOKIE = 'csrftoken';

/** The value of a non-httpOnly cookie by name (httpOnly is not visible to JS at all). */
export function readCookie(cookieName: string): string | null {
  if (typeof document === 'undefined') return null;
  for (const part of document.cookie.split(';')) {
    const [name, ...rest] = part.trim().split('=');
    if (name === cookieName) return decodeURIComponent(rest.join('='));
  }
  return null;
}

export function readCsrfCookie(): string | null {
  return readCookie(CSRF_COOKIE);
}

let pending: Promise<string | null> | null = null;

/**
 * The token from the cookie; if there is no cookie yet — one GET /auth/csrf/ request for all parallel calls.
 */
export async function getCsrfToken(): Promise<string | null> {
  const existing = readCsrfCookie();
  if (existing) return existing;
  if (typeof window === 'undefined') return null;
  if (!pending) {
    pending = fetch(`${API}/api/v1/auth/csrf/`, { credentials: 'include', signal: AbortSignal.timeout(20_000) })
      .then(() => readCsrfCookie())
      .catch(() => null)
      .finally(() => { pending = null; });
  }
  return pending;
}
