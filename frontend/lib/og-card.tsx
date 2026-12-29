import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { ImageResponse } from 'next/og';
import { SITE_NAME } from '@/lib/site';
import { INTERNAL_API_URL, internalHeaders } from '@/lib/config.server';

/**
 * Generation of OG images (task 6.3b).
 *
 * The font is a local file in the repository (frontend/assets, Noto Sans, SIL OFL 1.1),
 * nothing is loaded from the network at runtime. Cyrillic, including Ї Є І Ґ, is in the font.
 * The image is built only from public fields (make, model, year, price): no phone, no contacts.
 */
export const OG_SIZE = { width: 1200, height: 630 } as const;
export const OG_CONTENT_TYPE = 'image/png';

/** Service header X-OG-Variant: brand stub / card with data / card with photo (for tests). */
export type OgVariant = 'brand' | 'item' | 'photo';

// Not longer than the page itself lives (revalidate <= 60 s).
export const ITEM_CACHE = 'public, max-age=60, s-maxage=60';

const apiUrl = INTERNAL_API_URL;

// A separate variable: /media/ in production is served by nginx (the media volume), not by Django (there only
// with DEBUG).
const mediaUrl = process.env.INTERNAL_MEDIA_URL ?? 'http://nginx';
const MAX_PHOTO_BYTES = 4 * 1024 * 1024;
// Only listing photos: other /media/ files (tracking, attachments) do not get into the preview.
const PHOTO_PREFIX = '/media/local_listings/';

const NAVY = '#0b1f3a';
const BLUE = '#1d4ed8';

async function fonts() {
  const [regular, bold] = await Promise.all([
    readFile(join(process.cwd(), 'assets/NotoSans-Regular.ttf')),
    readFile(join(process.cwd(), 'assets/NotoSans-Bold.ttf')),
  ]);
  return [
    { name: 'Noto Sans', data: regular, style: 'normal' as const, weight: 400 as const },
    { name: 'Noto Sans', data: bold, style: 'normal' as const, weight: 700 as const },
  ];
}

/**
 * We render into a buffer right away, so that a generation error can be caught (fallback) rather than sending
 * a broken stream.
 */
async function render(element: React.ReactElement, cacheControl: string, variant: OgVariant): Promise<Response> {
  const img = new ImageResponse(element, { ...OG_SIZE, fonts: await fonts() });
  const body = await img.arrayBuffer();
  return new Response(body, {
    headers: { 'Content-Type': OG_CONTENT_TYPE, 'Cache-Control': cacheControl, 'X-OG-Variant': variant },
  });
}

const PAGE_STYLE = {
  width: '100%',
  height: '100%',
  display: 'flex',
  flexDirection: 'column' as const,
  justifyContent: 'space-between',
  padding: 64,
  color: 'white',
  fontFamily: 'Noto Sans',
  backgroundImage: `linear-gradient(135deg, ${NAVY} 0%, ${BLUE} 100%)`,
};

function Brand() {
  return <div style={{ display: 'flex', fontSize: 40, fontWeight: 700, letterSpacing: 1 }}>{SITE_NAME}</div>;
}

/** The brand image without any digits: home, calculator, fallback on failure. */
export async function brandCard(
  tagline = 'Авто з США під ключ',
  sub = 'Калькулятор вартості, доставка, розмитнення, оголошення по Україні',
  cacheControl = 'public, max-age=86400, s-maxage=86400',
): Promise<Response> {
  return render(
    <div style={PAGE_STYLE}>
      <Brand />
      <div style={{ display: 'flex', flexDirection: 'column' }}>
        <div style={{ display: 'flex', fontSize: 88, fontWeight: 700, lineHeight: 1.1 }}>{tagline}</div>
        <div style={{ display: 'flex', fontSize: 34, marginTop: 24, opacity: 0.85 }}>{sub}</div>
      </div>
      <div style={{ display: 'flex', fontSize: 28, opacity: 0.7 }}>Copart · IAAI · Україна</div>
    </div>,
    cacheControl,
    'brand',
  );
}

export interface ItemCardData {
  title: string;
  /** An already formatted price in the object's currency, without recalculation at the rate. */
  price: string;
  label: string;
  /** data: URL of a photo (only for local listings). */
  photo?: string | null;
}

function titleSize(title: string): number {
  if (title.length <= 20) return 84;
  if (title.length <= 32) return 66;
  return 52;
}

/** The card of a lot/listing: make, model, year, price; with a photo or without. */
export async function itemCard({ title, price, label, photo }: ItemCardData): Promise<Response> {
  return render(
    <div style={{ ...PAGE_STYLE, padding: 0, flexDirection: 'row' }}>
      <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', padding: 64, flex: 1 }}>
        <Brand />
        <div style={{ display: 'flex', flexDirection: 'column' }}>
          <div style={{ display: 'flex', fontSize: 30, opacity: 0.8, marginBottom: 16 }}>{label}</div>
          <div style={{ display: 'flex', fontSize: titleSize(title), fontWeight: 700, lineHeight: 1.1, maxHeight: 300, overflow: 'hidden' }}>
            {title}
          </div>
          <div style={{ display: 'flex', fontSize: 64, fontWeight: 700, marginTop: 32 }}>{price}</div>
        </div>
        <div style={{ display: 'flex', fontSize: 26, opacity: 0.7 }}>Детальніше на {SITE_NAME}</div>
      </div>
      {photo ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={photo} alt="" width={460} height={630} style={{ width: 460, height: 630, objectFit: 'cover' }} />
      ) : null}
    </div>,
    ITEM_CACHE,
    photo ? 'photo' : 'item',
  );
}

/**
 * The photo of a listing as a data URL. Fetched only from INTERNAL_MEDIA_URL (the host is fixed: SSRF is
 * impossible),
 * only the path /media/local_listings/, without redirects, with a timeout; jpeg/png up to 4 MB. Otherwise —
 * no photo.
 */
export async function loadMediaPhoto(rawUrl: string | null | undefined): Promise<string | null> {
  if (!rawUrl) return null;
  try {
    const path = new URL(rawUrl, 'http://placeholder.invalid').pathname;
    if (!path.startsWith(PHOTO_PREFIX) || path.includes('..')) return null;
    const res = await fetch(`${mediaUrl}${path}`, {
      redirect: 'error',
      signal: AbortSignal.timeout(3000),
      next: { revalidate: 60 },
    });
    if (!res.ok) return null;
    const type = (res.headers.get('content-type') ?? '').split(';')[0].trim();
    if (type !== 'image/jpeg' && type !== 'image/png') return null;
    // We reject a large file before reading the body.
    if (Number(res.headers.get('content-length') ?? 0) > MAX_PHOTO_BYTES) return null;
    const buf = await res.arrayBuffer();
    if (buf.byteLength === 0 || buf.byteLength > MAX_PHOTO_BYTES) return null;
    return `data:${type};base64,${Buffer.from(buf).toString('base64')}`;
  } catch {
    return null;
  }
}

export const notFoundResponse = () => new Response(null, { status: 404 });

/** 'missing' — API 404, 'error' — failure/network, 'ok' — data. */
export async function fetchPublicJson<T>(
  path: string,
  revalidate = 60,
): Promise<{ kind: 'ok'; data: T } | { kind: 'missing' } | { kind: 'error' }> {
  try {
    const res = await fetch(`${apiUrl}${path}`, { headers: internalHeaders(), next: { revalidate } });
    if (res.status === 404) return { kind: 'missing' };
    if (!res.ok) return { kind: 'error' };
    return { kind: 'ok', data: (await res.json()) as T };
  } catch {
    return { kind: 'error' };
  }
}
