import { API_URL } from '@/lib/config';
/**
 * Minimal report about a frontend error to monitoring (task 7.6, 08-Q17).
 *
 * It goes to the backend (`/api/v1/monitoring/client-errors/`), which forwards it to Sentry/GlitchTip:
 * the DSN does not get into the client JS. The stack and user data are not sent; the path is without query.
 */
const ENDPOINT = '/api/v1/monitoring/client-errors/';

export type ErrorReport = {
  message: string;
  digest?: string;
  path?: string;
  component?: 'frontend' | 'frontend-ssr';
};

export function buildReport(error: { message?: string; digest?: string }, path: string,
  component: ErrorReport['component'] = 'frontend'): ErrorReport {
  return {
    message: (error.message || 'Unknown error').slice(0, 500),
    digest: (error.digest ?? '').slice(0, 100),
    path: path.split('?')[0].split('#')[0].slice(0, 300),
    component,
  };
}

export function reportError(error: { message?: string; digest?: string }) {
  if (typeof window === 'undefined') return;
  const api = API_URL;
  const body = JSON.stringify(buildReport(error, window.location.pathname));
  // keepalive: the report goes out even if the user immediately navigates to another page.
  // A network error of fetch comes back as a rejected promise, not a synchronous throw,
  // so .catch is enough: an error report must not break the page itself.
  void fetch(`${api}${ENDPOINT}`, {
    method: 'POST',
    body,
    headers: { 'Content-Type': 'application/json' },
    keepalive: true,
    credentials: 'omit',
  }).catch(() => undefined);
}
