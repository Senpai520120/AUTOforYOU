import { getSiteSettings } from '@/lib/site-settings';

/** The «About us» text from the site settings. Empty or API failure = null (no page and no link). */
export async function getAbout(): Promise<string | null> {
  const text = (await getSiteSettings())?.about_text?.trim();
  return text ? text : null;
}
