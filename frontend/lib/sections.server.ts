import { getAbout } from '@/lib/about';
import { getArticle, getCases, getPrices, hasBlogPosts, isHowItWorksPublished } from '@/lib/content';
import { hasLandings } from '@/lib/landings';
import { sectionFlags, type SiteSections } from '@/lib/sections';
import { getShownSettings } from '@/lib/site-settings';

/** Flags and published content for lib/sections.ts. The requests are cached, so every place may call it. */
export async function getSiteSections(): Promise<SiteSections> {
  const [settings, landings, howItWorks, about, customs, prices, cases, blog] = await Promise.all([
    getShownSettings(), hasLandings(), isHowItWorksPublished(), getAbout(), getArticle('customs'), getPrices(), getCases(), hasBlogPosts(),
  ]);
  return { flags: sectionFlags(settings), content: { landings, howItWorks, about: !!about, customs: !!customs, prices: prices.length > 0, cases: cases.length > 0, blog } };
}
