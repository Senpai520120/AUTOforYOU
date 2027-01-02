/**
 * /media/ for the image optimizer only: it gets our photos as relative paths (lib/media.ts) and asks this
 * server for them. In public nginx answers /media/ itself (media-location.conf.template). The bytes come over
 * the Docker network, not through the public address.
 */
export const dynamic = 'force-dynamic';

const PASSED_HEADERS = ['content-type', 'content-length', 'cache-control', 'etag', 'last-modified'];
const TIMEOUT_MS = 7000;

const empty = (status: number) => new Response(null, { status });

/** The path under /media/, re-encoded segment by segment; null if it could lead anywhere else. */
function safePath(pathname: string): string | null {
  if (!pathname.startsWith('/media/')) return null;
  try {
    const segments = pathname.slice('/media/'.length).split('/').map(decodeURIComponent);
    if (segments.some((s) => s === '' || s === '.' || s === '..' || /[/\\]/.test(s))) return null;
    return segments.map(encodeURIComponent).join('/');
  } catch {
    return null; // malformed percent-encoding
  }
}

export async function GET(request: Request): Promise<Response> {
  const path = safePath(new URL(request.url).pathname);
  if (path === null) return empty(404);

  let upstream: Response;
  try {
    upstream = await fetch(`${process.env.INTERNAL_MEDIA_URL ?? 'http://nginx'}/media/${path}`, {
      // A compressed answer would not match its content-length after fetch unpacks it.
      headers: { 'Accept-Encoding': 'identity' },
      redirect: 'error',
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    return empty(502);
  }

  const type = upstream.headers.get('content-type') ?? '';
  // SVG can carry scripts, and the optimizer refuses it anyway.
  if (!upstream.ok || !type.startsWith('image/') || type.startsWith('image/svg')) {
    await upstream.body?.cancel();
    return empty(upstream.ok || upstream.status === 404 ? 404 : 502);
  }

  const headers = new Headers({ 'X-Content-Type-Options': 'nosniff' });
  for (const name of PASSED_HEADERS) {
    const value = upstream.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  return new Response(upstream.body, { headers });
}
