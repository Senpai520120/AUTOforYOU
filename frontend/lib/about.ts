import { getSiteSettings } from '@/lib/site-settings';

/** The «About us» text from the site settings. Empty or API failure = null (no page and no link). */
export async function getAbout(revalidate = 60): Promise<string | null> {
  const text = (await getSiteSettings(revalidate))?.about_text?.trim();
  return text ? text : null;
}
