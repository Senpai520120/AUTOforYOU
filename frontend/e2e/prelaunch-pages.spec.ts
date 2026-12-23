/**
 * E2E: pages that stay hidden until the owner publishes content (13.28, 13.23, 13.24).
 * Data comes from e2e_seed; SSR and sitemap are fetch-cached, so the first checks retry.
 */
import { test, expect } from './fixtures';
import { PAGE_CACHE } from './helpers/timeouts';

test.describe('Price list /prices (13.28)', () => {
  test('a published row is shown, linked from the footer and listed in the sitemap', async ({ page, request }) => {
    test.setTimeout(90_000);
    await expect(async () => {
      expect((await page.goto('/prices'))?.status()).toBe(200);
      expect(await (await request.get('/sitemap.xml')).text()).toContain('/prices</loc>');
    }).toPass(PAGE_CACHE);
    const list = page.getByTestId('price-list');
    await expect(list).toContainText('[E2E] Послуга');
    await expect(list).toContainText('$100');
    await expect(list).toContainText('[E2E] Етап оплати');
    await expect(page.locator('footer a[href="/prices"]')).toBeVisible();
  });
});

test.describe('Plan versus fact /cases (13.23)', () => {
  test('a consented case is shown on the page and the home page without consent fields', async ({ page, request }) => {
    test.setTimeout(90_000);
    await expect(async () => {
      expect((await page.goto('/cases'))?.status()).toBe(200);
      expect(await (await request.get('/sitemap.xml')).text()).toContain('/cases</loc>');
    }).toPass(PAGE_CACHE);
    const card = page.getByTestId('case-card').filter({ hasText: '[E2E] Авто кейсу' });
    await expect(card.getByTestId('case-difference')).toHaveText('+$300');
    expect(JSON.stringify(await (await request.get('/api/v1/content/cases/')).json())).not.toContain('consent');
    await expect(async () => {
      await page.goto('/');
      await expect(page.getByTestId('home-cases')).toContainText('[E2E] Авто кейсу', { timeout: 2_000 });
    }).toPass(PAGE_CACHE);
  });
});

test.describe('Model selections (13.24)', () => {
  test('a budget page lists models and is linked; an electric page without models is absent', async ({ page, request }) => {
    test.setTimeout(90_000);
    await expect(async () => {
      expect((await page.goto('/prigon/selection/e2e-budget'))?.status()).toBe(200);
      expect(await (await request.get('/sitemap.xml')).text()).toContain('/prigon/selection/e2e-budget</loc>');
    }).toPass(PAGE_CACHE);
    await expect(page.getByTestId('landing-index')).toContainText('Toyota Camry');
    expect((await page.goto('/prigon/selection/e2e-electric'))?.status()).toBe(404);
    expect(await (await request.get('/sitemap.xml')).text()).not.toContain('e2e-electric');
    await expect(async () => {
      await page.goto('/prigon');
      await expect(page.getByTestId('landing-selections').locator('a[href="/prigon/selection/e2e-budget"]')).toBeVisible({ timeout: 2_000 });
    }).toPass(PAGE_CACHE);
  });
});
