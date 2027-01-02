/**
 * E2E: module freeze (task 2.8). The stack is started with LOTS/B2B/DEALERS/SHIPMENTS/LEGACY_CARS = false (as
 * in prod).
 * Run from frontend/ on the e2e stack (docker-compose.e2e.yml).
 */
import { test, expect, storageStatePath } from './fixtures';

const MODULES = ['lots', 'b2b', 'dealers', 'shipments'];

test.beforeEach(async ({ request }) => {
  const settings = await (await request.get('/api/v1/site-settings/')).json();
  const on = MODULES.filter((name) => settings[`${name}_enabled`]);
  test.skip(on.length > 0, `modules are on: ${on.join(', ')}`);
});

test.describe('Modules frozen: interface @smoke', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('home leads to the calculator; the header has no lot catalog, B2B or dealers', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('button', { name: 'Порахувати вартість' })).toBeVisible();

    const nav = page.getByRole('banner');
    for (const href of ['/listings', '/b2b', '/dealers/apply']) {
      await expect(nav.locator(`a[href="${href}"]`)).toHaveCount(0);
    }
    await expect(page.locator('main a[href="/listings"]')).toHaveCount(0);
  });

  test('sitemap without /listings, robots blocks the frozen sections', async ({ request }) => {
    const sitemap = await (await request.get('/sitemap.xml')).text();
    expect(sitemap).not.toContain('/listings');

    const robots = await (await request.get('/robots.txt')).text();
    expect(robots).not.toMatch(/Allow: \/listings/);
    for (const path of ['/listings', '/b2b', '/dealers']) {
      expect(robots).toContain(`Disallow: ${path}`);
    }
  });

  test('404 page leads to the calculator', async ({ page }) => {
    const resp = await page.goto('/no-such-page-2-8');
    expect(resp?.status()).toBe(404);
    await expect(page.getByRole('link', { name: 'Порахувати вартість' })).toHaveAttribute('href', '/calculator');
  });
});

test.describe('Modules frozen: direct link bypass', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  for (const path of ['/listings', '/listings/1', '/b2b', '/dealers/apply']) {
    test(`${path} → 404`, async ({ page }) => {
      const resp = await page.goto(path);
      expect(resp?.status()).toBe(404);
      await expect(page.getByRole('heading', { name: 'Сторінку не знайдено' })).toBeVisible();
    });
  }

  // app/me/loading.tsx starts the stream before the layout of the shipments segment, so the status is already
  // 200:
  // notFound() in the middle of a stream gives a 404 page and noindex
  // (next/dist/docs/01-app/02-guides/streaming.md,
  // "The HTTP contract"). The data is covered by the API: /api/v1/auth/me/shipments/ → 404 (test below).
  // A guest going to /me/* is redirected by proxy.ts (6.2), so the module's 404 is checked under a logged-in
  // user.
  test('/me/shipments → 404 page with noindex', async ({ browser }) => {
    const ctx = await browser.newContext({ storageState: storageStatePath('buyer') });
    const page = await ctx.newPage();
    await page.goto('/me/shipments');
    await expect(page.getByRole('heading', { name: 'Сторінку не знайдено' })).toBeVisible();
    await expect(page.locator('meta[name="robots"][content*="noindex"]').first()).toBeAttached();
    await ctx.close();
  });

  for (const path of [
    '/api/v1/listings/',
    '/api/v1/vehicles/',
    '/api/v1/b2b/board/',
    '/api/v1/shipments/',
    '/api/v1/auth/me/shipments/',
    '/api/calculate/',
    '/api/list/',
  ]) {
    test(`GET ${path} → 404`, async ({ request }) => {
      expect((await request.get(path)).status()).toBe(404);
    });
  }

  test('NHTSA VIN decoder is not frozen', async ({ request }) => {
    expect((await request.get('/api/v1/vehicles/SHORT/decode/')).status()).toBe(400);
  });
});

test.describe('Modules frozen: logged-in user', () => {
  test('buyer: POST /api/v1/listings/create/ → 404 (before the permission check)', async ({ api }) => {
    const buyer = await api('buyer');
    expect((await buyer.post('/api/v1/listings/create/', { data: {} })).status()).toBe(404);
  });

  test('staff: even the admin gets 404 from the frozen APIs', async ({ api }) => {
    const staff = await api('staff');
    expect((await staff.get('/api/v1/listings/')).status()).toBe(404);
    expect((await staff.get('/api/v1/vehicles/')).status()).toBe(404);
  });

  test('/me without the container tiles', async ({ browser, asRole }) => {
    const ctx = await browser.newContext({ storageState: asRole('buyer') });
    const page = await ctx.newPage();
    await page.goto('/me');
    await expect(page.getByRole('main').getByRole('link', { name: /Мої розрахунки/ })).toBeVisible();
    await expect(page.locator('a[href="/me/shipments"]')).toHaveCount(0);
    await ctx.close();
  });

  test('site-settings returns the flags as off', async ({ request }) => {
    const data = await (await request.get('/api/v1/site-settings/')).json();
    expect(data).toMatchObject({
      lots_enabled: false, b2b_enabled: false, dealers_enabled: false, shipments_enabled: false,
    });
  });
});
