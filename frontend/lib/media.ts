/**
 * How the backend's photos are handed to next/image (components/ui/MediaImage.tsx).
 *
 * Our own public address is cut down to /media/...: the optimizer would otherwise go out to the internet and
 * back to the same machine. The relative path is served by app/media/[...path]/route.ts over the Docker
 * network.
 *
 * Photos from a local host (dev/e2e: http://localhost/media/...) do not go through /_next/image at all:
 * Next 16 forbids local IPs for the optimizer, so they are `unoptimized` and the browser takes them directly.
 * Other hosts (S3/R2) stay on the optimizer; the allowlist is in next.config.ts.
 */
import { API_URL } from './config';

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

export function mediaSrc(src: string): string {
  if (isLocalMediaUrl(src)) return src;
  try {
    const url = new URL(src);
    // A query string stays absolute: Next refuses it on local paths without images.localPatterns.
    const ours = url.origin === new URL(API_URL).origin && url.pathname.startsWith('/media/') && !url.search;
    return ours ? url.pathname : src;
  } catch {
    return src; // not an absolute address
  }
}
