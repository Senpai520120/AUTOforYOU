import type { MetadataRoute } from 'next';
import type { BlogCard, Listing, LocalListing, PaginatedResponse } from '@/lib/types';
import { ApiUnavailableError, serverGet } from '@/lib/server-api';
import { isC2CEnabled } from '@/lib/c2c';
import { getSiteSettings, isModuleEnabled } from '@/lib/site-settings';
import { getArticle, getCases, getPrices, isHowItWorksPublished } from '@/lib/content';
import { getLandingList, getSelections } from '@/lib/landings';
import { getAbout } from '@/lib/about';
import { absoluteUrl } from '@/lib/site';
import type { CatalogCity } from '@/lib/services';
import { listingSlug } from '@/lib/utils';
import { hubPath, type HubAddress } from '@/lib/hubs';

// Залежить від прапорців з API: без цього збірка запекла б значення на момент build.
export const dynamic = 'force-dynamic';

/** Захисний потолок кількості URL (ліміт протоколу — 50 000). Змінна SITEMAP_MAX_URLS у .env. */
function maxUrls(): number {
  const n = Number(process.env.SITEMAP_MAX_URLS);
  return Number.isInteger(n) && n > 0 ? n : 45000;
}

/**
 * Усі сторінки списку: йдемо по page=N, поки є `next`. Збій API логуємо й віддаємо те,
 * що вже зібрано (порожній результат при помилці не підміняємо мовчки — 11-Q12).
 * Успішні відповіді кешуються fetch'ем; відповідь з помилкою Next не кешує.
 */
async function fetchAll<T>(path: string, limit: number): Promise<T[]> {
  const sep = path.includes('?') ? '&' : '?';
  const items: T[] = [];
  for (let page = 1; items.length < limit; page++) {
    const data = await serverGet<PaginatedResponse<T>>(`${path}${sep}page=${page}`, 600);
    if (!data) {
      console.error(`[sitemap] не вдалося отримати ${path} (сторінка ${page}); у sitemap потрапило ${items.length} URL`);
      break;
    }
    items.push(...data.results);
    if (!data.next || data.results.length === 0) break;
  }
  return items.slice(0, limit);
}

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  // A 5xx keeps the previous map; a short one would tell that whole sections are gone.
  if ((await getSiteSettings()) === null) throw new ApiUnavailableError();
  const limit = maxUrls();
  const [c2c, lotsOn, servicesOn, howItWorksOn, landings, about, customs, prices, cases, selections] = await Promise.all([
    isC2CEnabled(), isModuleEnabled('lots'), isModuleEnabled('services'), isHowItWorksPublished(600),
    getLandingList(600), getAbout(600), getArticle('customs', 600),
    getPrices(600), getCases(600), getSelections(600),
  ]);

  // Category and category+city pages, only those that have masters.
  const serviceCities = servicesOn ? await serverGet<CatalogCity[]>('/api/v1/services/cities/', 600) : null;
  const servicePaths = new Set((serviceCities ?? []).flatMap(city => city.categories.flatMap(
    slug => [`/services/${slug}`, `/services/${slug}?city=${city.id}`])));
  const serviceRoutes: MetadataRoute.Sitemap = (servicesOn ? ['/services', ...servicePaths] : []).map(path => ({
    url: absoluteUrl(path), changeFrequency: 'weekly' as const, priority: 0.6,
  }));

  // 9.9: make, model and city pages that have enough ads; the API names only those.
  const hubs = c2c ? await serverGet<{ results: HubAddress[] }>('/api/v1/local/hubs/', 600) : null;
  const hubRoutes: MetadataRoute.Sitemap = (hubs?.results ?? []).map(h => ({
    url: absoluteUrl(hubPath({
      make: h.make, model: h.model ?? undefined, region: h.region ?? undefined, city: h.city ?? undefined,
    })),
    changeFrequency: 'daily' as const,
    priority: 0.7,
  }));

  // 9.21: the API names only the dealer pages that may be indexed.
  const dealers = c2c ? await fetchAll<{ slug: string; updated_at: string }>('/api/v1/local/dealers/', limit) : [];
  const dealerRoutes: MetadataRoute.Sitemap = dealers.map(d => ({
    url: absoluteUrl(`/dealers/${d.slug}`),
    lastModified: new Date(d.updated_at),
    changeFrequency: 'daily' as const,
    priority: 0.6,
  }));

  // Only published articles come from the API; without them /blog answers 404.
  const posts = await fetchAll<BlogCard>('/api/v1/content/blog/', limit);
  const blogRoutes: MetadataRoute.Sitemap = posts.map(p => ({
    url: absoluteUrl(`/blog/${p.slug}`),
    lastModified: new Date(p.updated_at),
    changeFrequency: 'monthly' as const,
    priority: 0.6,
  }));

  // Статичні сторінки. /calculator навмисно немає: він noindex (11-Q5).
  const staticRoutes: MetadataRoute.Sitemap = [
    { url: absoluteUrl('/'), changeFrequency: 'daily', priority: 1 },
    ...(c2c ? [{ url: absoluteUrl('/ua'), changeFrequency: 'hourly' as const, priority: 0.9 }] : []),
    ...(c2c ? [{ url: absoluteUrl('/sell'), changeFrequency: 'monthly' as const, priority: 0.6 }] : []),
    // Юридичні документи мають бути публічно доступними та індексованими
    { url: absoluteUrl('/terms'), changeFrequency: 'yearly', priority: 0.3 },
    { url: absoluteUrl('/rules'), changeFrequency: 'yearly', priority: 0.3 },
    { url: absoluteUrl('/refund'), changeFrequency: 'yearly', priority: 0.3 },
    { url: absoluteUrl('/privacy'), changeFrequency: 'yearly', priority: 0.3 },
    { url: absoluteUrl('/cookies'), changeFrequency: 'yearly', priority: 0.3 },
    ...(howItWorksOn ? [{ url: absoluteUrl('/how-it-works'), changeFrequency: 'monthly' as const, priority: 0.6 }] : []),
    ...(about ? [{ url: absoluteUrl('/about'), changeFrequency: 'monthly' as const, priority: 0.5 }] : []),
    { url: absoluteUrl('/contacts'), changeFrequency: 'monthly', priority: 0.5 },
    ...(customs ? [{ url: absoluteUrl('/customs'), lastModified: new Date(customs.updated_at), changeFrequency: 'monthly' as const, priority: 0.6 }] : []),
    ...(prices.length ? [{ url: absoluteUrl('/prices'), changeFrequency: 'monthly' as const, priority: 0.5 }] : []),
    ...(cases.length ? [{ url: absoluteUrl('/cases'), changeFrequency: 'monthly' as const, priority: 0.5 }] : []),
    ...(posts.length ? [{ url: absoluteUrl('/blog'), changeFrequency: 'weekly' as const, priority: 0.5 }] : []),
    // Сторінки моделей (2.16): лише опубліковані з розрахунком; збій API = порожній список, sitemap не падає.
    ...(landings && landings.length ? [{ url: absoluteUrl('/prigon'), changeFrequency: 'weekly' as const, priority: 0.6 }] : []),
    ...(lotsOn ? [{ url: absoluteUrl('/listings'), changeFrequency: 'daily' as const, priority: 0.9 }] : []),
    ...serviceRoutes,
  ];

  let room = Math.max(0, limit - staticRoutes.length - hubRoutes.length - dealerRoutes.length - blogRoutes.length);

  // Лоти: тільки при увімкненому LOTS_ENABLED; URL — канонічний slug (11-Q2).
  let lotRoutes: MetadataRoute.Sitemap = [];
  if (lotsOn) {
    const [inStock, inTransit] = await Promise.all([
      fetchAll<Listing>('/api/v1/listings/?status=in_stock', room),
      fetchAll<Listing>('/api/v1/listings/?status=in_transit', room),
    ]);
    lotRoutes = [...inStock, ...inTransit].filter(l => !l.is_demo).slice(0, room).map(l => ({
      url: absoluteUrl(`/listings/${listingSlug(l)}`),
      lastModified: new Date(l.updated_at),
      changeFrequency: 'daily' as const,
      priority: 0.8,
    }));
    room -= lotRoutes.length;
  }

  // Активні місцеві оголошення (публічний ендпоінт віддає тільки їх); C2C вимкнено — не запитуємо.
  let localRoutes: MetadataRoute.Sitemap = [];
  if (c2c) {
    const local = await fetchAll<LocalListing>('/api/v1/local/listings/', room);
    localRoutes = local.map(l => ({
      url: absoluteUrl(`/local/${l.id}`),
      lastModified: new Date(l.updated_at),
      changeFrequency: 'daily' as const,
      priority: 0.8,
    }));
  }

  const landingRoutes: MetadataRoute.Sitemap = (landings ?? []).map(l => ({
    url: absoluteUrl(`/prigon/${l.slug}`),
    lastModified: new Date(l.updated_at),
    changeFrequency: 'weekly' as const,
    priority: 0.7,
  }));

  const selectionRoutes: MetadataRoute.Sitemap = selections.map(s => ({
    url: absoluteUrl(`/prigon/selection/${s.slug}`),
    lastModified: new Date(s.updated_at),
    changeFrequency: 'weekly' as const,
    priority: 0.6,
  }));

  return [...staticRoutes, ...hubRoutes, ...dealerRoutes, ...selectionRoutes, ...landingRoutes, ...blogRoutes, ...lotRoutes, ...localRoutes];
}
