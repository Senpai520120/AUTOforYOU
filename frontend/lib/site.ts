import { SITE_URL } from '@/lib/config';

// The site address lives in lib/config.ts (task 6.4); it remains here for import compatibility.
export { SITE_URL };

export const SITE_NAME = 'AUTOforYOU';

/** The absolute address for a path of the site ('/ua' → 'https://…/ua'). */
export function absoluteUrl(path: string): string {
  return `${SITE_URL}${path.startsWith('/') ? path : `/${path}`}`;
}
