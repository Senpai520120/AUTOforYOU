import { getAbout } from '@/lib/about';
import { isHowItWorksPublished } from '@/lib/content';
import { hasLandings } from '@/lib/landings';
import { sectionFlags, type SiteSections } from '@/lib/sections';
import { getSiteSettings } from '@/lib/site-settings';

/** Flags and published content for lib/sections.ts. The requests are cached, so every place may call it. */
export async function getSiteSections(): Promise<SiteSections> {
  const [settings, landings, howItWorks, about] = await Promise.all([
    getSiteSettings(), hasLandings(), isHowItWorksPublished(), getAbout(),
  ]);
  return { flags: sectionFlags(settings), content: { landings, howItWorks, about: !!about } };
}
