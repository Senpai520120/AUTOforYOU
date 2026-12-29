import type { Metadata } from 'next';
import { SITE_NAME, absoluteUrl } from '@/lib/site';

export const DESCRIPTION_MAX = 160;

// The same alt as in app/opengraph-image.tsx.
export const BRAND_IMAGE_ALT = 'AUTOforYOU - авто з США під ключ';

/** Trims the description to 160 characters at a word boundary, with «…». */
export function truncateDescription(text: string, max = DESCRIPTION_MAX): string {
  const clean = text.replace(/\s+/g, ' ').trim();
  if (clean.length <= max) return clean;
  const cut = clean.slice(0, max - 1);
  const lastSpace = cut.lastIndexOf(' ');
  return `${(lastSpace > max * 0.6 ? cut.slice(0, lastSpace) : cut).trimEnd()}…`;
}

export interface SeoInput {
  /** The heading without the suffix: the template from layout.tsx adds « | AUTOforYOU» once. */
  title: string;
  /** true — the heading «as is», without the template (home). */
  absoluteTitle?: boolean;
  description: string;
  /** The canonical path without query ('/ua', '/local/5'). */
  path: string;
  /** The absolute address of the image; without it the brand image `/opengraph-image` is substituted. */
  image?: string;
  /**
   * The segment has its own opengraph-image file (home, calculator, lot, listing): Next adds
   * it itself. Without this flag the brand image is added: the page's openGraph does not inherit the file
   * image
   * of the root segment (a Next trap), and /privacy, /ua would remain without og:image.
   */
  ownImage?: boolean;
  /** noindex; follow stays true, unless followLinks is disabled. */
  noindex?: boolean;
  followLinks?: boolean;
}

/**
 * The single assembly of the page metadata (task 6.3).
 *
 * The Next trap: the page's `openGraph` FULLY replaces `openGraph` from layout.tsx
 * (the objects do not merge by fields), so siteName/locale/type are added here each time.
 * Pages do not write openGraph/twitter by hand.
 */
export function buildMetadata(input: SeoInput): Metadata {
  const brandImage = { url: absoluteUrl('/opengraph-image'), width: 1200, height: 630, alt: BRAND_IMAGE_ALT };
  const ogImage = input.image
    ? { url: input.image, width: 1200, height: 630, alt: input.title }
    : input.ownImage
      ? undefined
      : brandImage;
  const description = truncateDescription(input.description);
  const url = absoluteUrl(input.path);
  const ogTitle = input.absoluteTitle ? input.title : `${input.title} | ${SITE_NAME}`;
  return {
    title: input.absoluteTitle ? { absolute: input.title } : input.title,
    description,
    alternates: { canonical: url },
    ...(input.noindex ? { robots: { index: false, follow: input.followLinks ?? true } } : {}),
    openGraph: {
      title: ogTitle,
      description,
      url,
      siteName: SITE_NAME,
      locale: 'uk_UA',
      type: 'website',
      ...(ogImage ? { images: [ogImage] } : {}),
    },
    twitter: {
      card: 'summary_large_image',
      title: ogTitle,
      description,
      ...(ogImage ? { images: [ogImage] } : {}),
    },
  };
}

/** Whether the query has any filter besides `page` (such pages are not indexed). */
export function hasFilters(params: Record<string, string | string[] | undefined>): boolean {
  return Object.entries(params).some(([key, raw]) => {
    if (key === 'page') return false;
    const value = Array.isArray(raw) ? raw[0] : raw;
    return value !== undefined && value !== '';
  });
}
