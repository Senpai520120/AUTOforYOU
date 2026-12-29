/**
 * Photos from a local host (dev/e2e: http://localhost/media/...) cannot be served via /_next/image:
 * Next 16 forbids local IPs for the optimizer ("url" parameter is not allowed), and in the frontend container
 * localhost:80 is itself. Such photos go into `<Image unoptimized>`: the browser takes them directly
 * via nginx. Production (domain/S3/R2) stays on the optimizer; the images settings in
 * next.config.ts (SSRF protection) are not changed.
 */
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]']);

export function isLocalMediaUrl(src: unknown): boolean {
  if (typeof src !== 'string' || !src) return false;
  if (src.startsWith('/') && !src.startsWith('//')) return src.startsWith('/media/');
  try {
    return LOCAL_HOSTS.has(new URL(src).hostname);
  } catch {
    return false;
  }
}
