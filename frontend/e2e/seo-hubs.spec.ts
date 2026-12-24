/**
 * E2E 9.9: make, model and city pages of the private catalogue.
 * The mode (C2C) and the seeded makes are read from the API; blocks of the other mode are skipped with a reason.
 */
import type { APIRequestContext, Page } from '@playwright/test';
import { test, expect } from './fixtures';

const GUEST = { cookies: [], origins: [] };

type Ad = { id: number; make: string; model: string; make_id: number | null; city: number };
type Link = { slug: string; name: string; count: number };
type Hub = {
  make: Link; model: Link | null; count: number; indexable: boolean;
  models: Link[]; cities: (Link & { region_slug: string })[];
};

let c2c = false;
let hub: Hub | undefined;

async function readHub(ctx: APIRequestContext, query: Record<string, string>): Promise<Hub> {
  const res = await ctx.get(`/api/v1/local/hub/?${new URLSearchParams(query)}`);
  expect(res.status()).toBe(200);
  return res.json();
}

const path = (url: string) => new URL(url).pathname;
const canonicalPath = async (page: Page) => path((await page.locator('link[rel="canonical"]').getAttribute('href'))!);
const jsonLd = async (page: Page) =>
  (await page.locator('script[type="application/ld+json"]').allTextContents()).map((s) => JSON.parse(s));

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  c2c = (await (await ctx.get('/api/v1/site-settings/')).json()).c2c_enabled === true;
  if (c2c) {
    const ads: Ad[] = (await (await ctx.get('/api/v1/local/listings/')).json()).results;
    const ad = ads.find((a) => a.make_id !== null);
    if (ad) hub = await readHub(ctx, { make: ad.make });
  }
  await ctx.dispose();
});

test.describe('SEO: сторінки марки, моделі та міста', () => {
  test.use({ storageState: GUEST });

  test.beforeEach(() => {
    test.skip(!c2c || !hub, 'C2C вимкнено або немає оголошень з маркою з довідника (e2e_seed)');
  });

  test('марка: h1, canonical, текст із фактами, картки, noindex лише для «тонкої» сторінки @smoke', async ({ page }) => {
    const address = `/ua/cars/${hub!.make.slug}`;
    const resp = await page.goto(address);
    expect(resp?.status()).toBe(200);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(`Купити ${hub!.make.name} в Україні`);
    await expect(page.getByTestId('hub-text')).toContainText(`активних оголошень у каталозі — ${hub!.count}`);
    await expect(page.getByRole('article').getByRole('link').first()).toBeVisible();
    expect(await canonicalPath(page)).toBe(address);
    const robots = page.locator('meta[name="robots"][content*="noindex"]');
    await expect(robots).toHaveCount(hub!.indexable ? 0 : 1);
  });

  test('фільтри в query не створюють нової адреси: canonical без query', async ({ page }) => {
    await page.goto(`/ua/cars/${hub!.make.slug}?fuel_type=diesel&utm_source=x`);
    expect(await canonicalPath(page)).toBe(`/ua/cars/${hub!.make.slug}`);
  });

  test('JSON-LD: BreadcrumbList та ItemList оголошень, без даних продавця', async ({ page }) => {
    await page.goto(`/ua/cars/${hub!.make.slug}`);
    const data = await jsonLd(page);
    const list = data.find((d) => d['@type'] === 'ItemList');
    expect(data.map((d) => d['@type'])).toContain('BreadcrumbList');
    for (const item of list.itemListElement) expect(path(item.url)).toMatch(/^\/local\/\d+$/);
    expect(JSON.stringify(data)).not.toMatch(/seller|telephone|vehicleIdentificationNumber|plate|\+380/i);
  });

  test('модель і місто: відкриваються за посиланнями зі сторінки марки', async ({ page }) => {
    const [model] = hub!.models;
    const [city] = hub!.cities;
    await page.goto(`/ua/cars/${hub!.make.slug}`);
    await page.getByRole('navigation', { name: `Моделі ${hub!.make.name}` })
      .getByRole('link', { name: `${hub!.make.name} ${model.name} ${model.count}`, exact: true }).click();
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(`Купити ${hub!.make.name} ${model.name} в Україні`);

    await page.getByRole('navigation', { name: `${hub!.make.name}: міста` }).getByRole('link').first().click();
    await expect(page).toHaveURL(new RegExp(`/ua/cities/${city.region_slug}/${city.slug}/`));
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(`Авто ${hub!.make.name}: ${city.name}`);
    await expect(page.getByRole('link', { name: 'Відкрити в каталозі з фільтрами' }))
      .toHaveAttribute('href', /[?&]city=\d+/);
  });

  test('інше написання веде на канонічну адресу (308), невідоме — 404', async ({ request }) => {
    const res = await request.get(`/ua/cars/${hub!.make.slug.toUpperCase()}`, { maxRedirects: 0 });
    expect(res.status()).toBe(308);
    expect(new URL(res.headers()['location'], 'http://x').pathname).toBe(`/ua/cars/${hub!.make.slug}`);
    for (const unknown of [
      '/ua/cars/e2e-no-such-make', `/ua/cars/${hub!.make.slug}/e2e-no-such-model`,
      `/ua/cities/e2e-no/e2e-no/${hub!.make.slug}`,
    ]) {
      expect((await request.get(unknown)).status(), unknown).toBe(404);
    }
  });

  test('з оголошення можна перейти на сторінку його марки', async ({ page }) => {
    const ads: Ad[] = (await (await page.request.get('/api/v1/local/listings/')).json()).results;
    const ad = ads.find((a) => a.make_id !== null)!;
    await page.goto(`/local/${ad.id}`);
    await page.getByRole('link', { name: ad.make, exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`/ua/cars/${hub!.make.slug}$`));
    await expect(page.getByRole('heading', { level: 1 })).toContainText(hub!.make.name);
  });

  test('OG-картка без фото оголошення', async ({ page, request }) => {
    await page.goto(`/ua/cars/${hub!.make.slug}`);
    const image = new URL((await page.locator('meta[property="og:image"]').getAttribute('content'))!);
    const res = await request.get(image.pathname + image.search);
    expect(res.status()).toBe(200);
    expect(['item', 'brand']).toContain(res.headers()['x-og-variant']);
  });

  test('sitemap: лише сторінки, яким вистачає оголошень', async ({ request }) => {
    const { results } = await (await request.get('/api/v1/local/hubs/')).json();
    const xml = await (await request.get('/sitemap.xml')).text();
    // Both are cached for a while, so only the thin page of this spec and the form of the addresses are checked.
    const inMap = [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => path(m[1]))
      .filter((p) => /^\/ua\/(cars|cities)\//.test(p));
    expect(inMap.length > 0).toBe(results.length > 0);
    const thin = hub!.models.find((m) => m.count === 1);
    if (thin) expect(inMap).not.toContain(`/ua/cars/${hub!.make.slug}/${thin.slug}`);
  });

  test('телефон: без горизонтального скролу @mobile', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/ua/cars/${hub!.make.slug}`);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });
});

test.describe('SEO: сторінки каталогу при вимкненому розділі', () => {
  test('усі адреси — 404', async ({ request }) => {
    test.skip(c2c, 'C2C увімкнено');
    for (const address of ['/ua/cars/toyota', '/ua/cars/toyota/camry', '/ua/cities/lvivska/lviv/toyota']) {
      expect((await request.get(address)).status(), address).toBe(404);
    }
  });
});
