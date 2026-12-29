import type { MetadataRoute } from 'next';
import { isC2CEnabled } from '@/lib/c2c';
import { getSiteSettings, isModuleEnabled } from '@/lib/site-settings';
import { absoluteUrl } from '@/lib/site';
import { buildRobotsRules } from '@/lib/robots-rules';

export const dynamic = 'force-dynamic';

export default async function robots(): Promise<MetadataRoute.Robots> {
  // Settings that did not load say nothing about the sections: a search engine keeps this file for a day.
  const unknown = (await getSiteSettings()) === null;
  const c2c = unknown || await isC2CEnabled();
  const lotsOn = unknown || await isModuleEnabled('lots');
  const common = {
    // The calculation by link (12.2) is meant for agents; the longer rule wins over `/api/`.
    allow: ['/', '/api/v1/pricing/calculate/'],
    disallow: [
      // `/me` without `$` would match by prefix `/media/…` (listing photos), so `/me$` and `/me/` are used.
      // `/media/` is NOT closed: otherwise the search engine would not see the photos. The same for `/b2b`.
      '/me$',
      '/me/',        // personal cabinet
      '/b2b$',
      '/b2b/',       // B2B board (dealers only)
      '/dealers/apply', // dealer application; dealer pages are open (9.21)
      '/local/new',  // application form
      '/local/*/edit',
      '/login',
      '/register',
      '/admin/',
      '/api/',
      // The lot catalog is closed while LOTS_ENABLED=false (task 2.8).
      ...(lotsOn ? [] : ['/listings']),
      // The section «Оголошення по Україні» is closed while C2C_ENABLED=false.
      ...(c2c ? [] : ['/ua', '/local/']),
    ],
  };
  return {
    rules: buildRobotsRules(common, {
      search: process.env.AI_SEARCH_BOTS,
      training: process.env.AI_TRAINING_BOTS,
    }),
    sitemap: absoluteUrl('/sitemap.xml'),
  };
}
