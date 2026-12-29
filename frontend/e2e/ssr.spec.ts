/**
 * E2E: catalogs must be rendered on the server.
 *
 * The check with JavaScript disabled is exactly what a search robot sees
 * without running scripts. Previously both catalogs loaded data in useEffect:
 * the HTML came with a skeleton, and the robot did not see a single listing, although
 * sitemap.ts promised it these pages.
 *
 * The skeleton is marked with the class animate-pulse - its presence without JS would mean
 * a return to client-side loading.
 */
import { test, expect } from './fixtures';
import type { Route } from '@playwright/test';

test.describe('Server rendering of catalogs @smoke', () => {
  test.use({ javaScriptEnabled: false });

  test('the catalog of Ukraine serves content without JavaScript', async ({ page }) => {
    // /ua has no loading.tsx on purpose: with it Next first serves the skeleton, and the catalog streams into
    // <div hidden>,
    // and without JS (incl. Bingbot/Twitterbot) only the skeleton is visible.
    const resp = await page.goto('/ua');
    expect(resp?.status()).toBe(200);

    await expect(page.getByRole('heading', { name: 'Авто в Україні' })).toBeVisible();
    // Either cards with a counter, or the empty state - but not the skeleton.
    await expect(page.getByText(/Знайдено:|Оголошень не знайдено/)).toBeVisible();
    await expect(page.locator('.animate-pulse')).toHaveCount(0);
  });

  test.fixme('2.8 → module frozen until 2.9/2.10/2.11/3.3: the import catalog serves content without JavaScript', async ({ page }) => {
    const resp = await page.goto('/listings');
    expect(resp?.status()).toBe(200);

    await expect(page.getByRole('heading', { name: 'Лоти з аукціонів' })).toBeVisible();
    await expect(page.getByText(/Знайдено:|Оголошень не знайдено/)).toBeVisible();
    await expect(page.locator('.animate-pulse')).toHaveCount(0);
  });

  test('the home page serves blocks without JavaScript', async ({ page }) => {
    await page.goto('/');

    await expect(page.getByRole('heading', { name: 'Пригон авто з США під ключ в Україну' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'Пригон авто з аукціонів США: як це працює' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'Скільки коштує пригон і розмитнення авто з США' })).toBeVisible();
  });

  test('sitemap contains the catalog of Ukraine', async ({ request }) => {
    const resp = await request.get('/sitemap.xml');
    expect(resp.status()).toBe(200);

    const xml = await resp.text();
    // Exact <loc> elements, not a substring (13-Q16): '/ua' as a substring would match any '/ua…'.
    const paths = [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => new URL(m[1]).pathname);
    // /ua is the only section with real listings.
    expect(paths).toContain('/ua');
    const { lots_enabled: lotsEnabled } = await (await request.get('/api/v1/site-settings/')).json();
    expect(paths.includes('/listings')).toBe(lotsEnabled);
    if (!lotsEnabled) expect(paths.filter((p) => p.startsWith('/listings'))).toEqual([]);
    expect(paths).toContain('/refund');
  });
});

test.describe('Listing photos in the server HTML (10.3) @smoke', () => {
  test('the photo address is public, without the internal backend host', async ({ request }) => {
    const html = await (await request.get('/ua')).text();
    // e2e_seed puts photos into the listings: without this the check below would pass empty.
    // Local photos (localhost) - unoptimized: direct /media/; remote ones - through /_next/image
    // (%2Fmedia%2F).
    expect(html).toMatch(/(?:%2Fmedia%2F|\/media\/)/);
    // The Next server goes to the API via http://backend:8000; this address must not get into the HTML.
    expect(html).not.toContain('backend:8000');
    expect(html).not.toContain('backend%3A8000');
  });

  test('a listing photo on /ua really loads (local media, unoptimized)', async ({ page }) => {
    await page.goto('/ua');
    // The [E2E] marker is in the description, it is not visible in the card: we take the first card with a photo
    // from /media/.
    const img = page.locator('article img[src*="/media/"]').first();
    await expect(img).toBeVisible();
    await expect(img).not.toHaveAttribute('src', /^data:/);
    await expect
      .poll(() => img.evaluate((el) => (el as HTMLImageElement).complete && (el as HTMLImageElement).naturalWidth))
      .toBeGreaterThan(0);
  });

  test('a photo that did not load does not loop requests', async ({ page }) => {
    // Without forcing a failure the test is green and unprotected: we force all photos to fail.
    // The optimized photo goes through /_next/image, unoptimized - directly from /media/ or S3/R2.
    let imageRequests = 0;
    const failImage = async (route: Route) => {
      // The next/font fonts live in /_next/static/media/ - these are not photos, we do not count them (11.13).
      if (route.request().url().includes('/_next/static/')) return route.continue();
      imageRequests += 1;
      await route.fulfill({ status: 404, body: '' });
    };
    await page.route('**/_next/image**', failImage);
    await page.route('**/media/**', failImage);
    await page.route(/\.(?:jpe?g|png|webp|avif)(?:\?.*)?$/i, failImage);
    await page.goto('/ua');
    const imgs = page.locator('article img');
    const cards = await imgs.count();
    expect(cards).toBeGreaterThan(0);
    // The failure really happened: all cards switched to the placeholder (data: address), not kept the photo.
    await expect(imgs.first()).toHaveAttribute('src', /^data:image\/svg\+xml/);
    expect(imageRequests).toBeGreaterThan(0);
    // A loop (replacing src in onError, which React resets) gives dozens of requests in seconds.
    await page.waitForTimeout(3000);
    expect(imageRequests).toBeLessThanOrEqual(cards * 2);
  });
});
