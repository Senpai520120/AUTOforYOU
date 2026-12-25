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
      // `/me` без `$` совпал бы по префиксу с `/media/…` (фото объявлений) — поэтому `/me$` и `/me/`.
      // `/media/` НЕ закрываем: иначе поисковик не увидит фото. То же для `/b2b`.
      '/me$',
      '/me/',        // личный кабинет
      '/b2b$',
      '/b2b/',       // B2B-доска (только дилеры)
      '/dealers/apply', // заявка дилера; сторінки автосалонів відкриті (9.21)
      '/local/new',  // форма подачи
      '/local/*/edit',
      '/login',
      '/register',
      '/admin/',
      '/api/',
      // Каталог лотів закритий, поки LOTS_ENABLED=false (задача 2.8).
      ...(lotsOn ? [] : ['/listings']),
      // Розділ «Оголошення по Україні» закритий, поки C2C_ENABLED=false.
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
