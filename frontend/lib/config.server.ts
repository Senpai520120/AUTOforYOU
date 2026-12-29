/**
 * Server addresses (task 7.3). `server-only`: importing from a client component breaks the build,
 * so the internal backend address (http://backend:8000) does not get into the browser bundle.
 */
import 'server-only';
import { API_URL } from './config';

/**
 * The API address for rendering on the server (in Docker — http://backend:8000), otherwise the same as for
 * the browser.
 */
export const INTERNAL_API_URL = (process.env.INTERNAL_API_URL ?? '').trim().replace(/\/+$/, '') || API_URL;

/**
 * Headers of the server request to the backend (task 12.4). `X-Internal-SSR-Key` excludes an SSR request
 * from the
 * anonymous limit (otherwise all visitors whose pages are rendered on the server would share one counter by
 * the container's IP).
 * The key is added ONLY when INTERNAL_API_URL is set (the internal docker network): without it
 * INTERNAL_API_URL
 * falls back to the external address, and the key must not travel over the network to a foreign host. The
 * value is read
 * at run time and is not logged anywhere. It can be imported only from server code (`server-only`).
 */
export function internalHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const key = (process.env.INTERNAL_SSR_KEY ?? '').trim();
  const internal = (process.env.INTERNAL_API_URL ?? '').trim() !== '';
  return key && internal ? { ...extra, 'X-Internal-SSR-Key': key } : { ...extra };
}
