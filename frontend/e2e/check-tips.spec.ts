/**
 * E2E: "How to check a car" tips on the C2C card and the absence of links to sections closed by flags (task
 * 10.29).
 * The mode is read from /api/v1/site-settings/; blocks of other modes are skipped via test.skip with a reason
 * (as in c2c-flag.spec.ts). Tip texts are `[E2E]` from e2e_seed.
 */
import { test, expect } from './fixtures';

const GUEST = { cookies: [], origins: [] };
let c2cOn = false;
let listingId: number | null = null;
let tips = '';

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const res = await ctx.get('/api/v1/site-settings/');
  expect(res.status()).toBe(200);
  const body = await res.json();
  c2cOn = body.c2c_enabled === true;
  tips = String(body.listing_check_tips ?? '');
  if (c2cOn) {
    const list = await ctx.get('/api/v1/local/listings/');
    listingId = (await list.json()).results?.[0]?.id ?? null;
  }
  await ctx.dispose();
});

test.describe('C2C disabled: no links to closed items', () => {
  test.beforeEach(() => test.skip(c2cOn, 'стек с C2C_ENABLED=true'));
  test.use({ storageState: GUEST });

  test('header, footer and home page without /ua and /local/new @smoke', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('banner')).toBeVisible();
    for (const href of ['/ua', '/local/new']) {
      await expect(page.locator(`header a[href="${href}"]`)).toHaveCount(0);
      await expect(page.locator(`footer a[href="${href}"]`)).toHaveCount(0);
      await expect(page.locator(`main a[href="${href}"]`)).toHaveCount(0);
    }
  });

  test('sitemap without /ua and /local/', async ({ request }) => {
    const sitemap = await (await request.get('/sitemap.xml')).text();
    expect(sitemap).not.toContain('/ua');
    expect(sitemap).not.toContain('/local/');
  });
});

test.describe('C2C enabled: tips on the card', () => {
  test.beforeEach(() => {
    test.skip(!c2cOn, 'стек с C2C_ENABLED=false');
    test.skip(listingId === null, 'в каталоге нет объявлений (запустите e2e_seed)');
  });
  test.use({ storageState: GUEST });

  test('tips block shown, texts come from settings', async ({ page }) => {
    test.skip(!tips.includes('[E2E]'), 'listing_check_tips не заполнен (стек без e2e_seed)');
    await page.goto(`/local/${listingId}`);
    const block = page.getByTestId('listing-check-tips');
    await expect(block).toBeVisible();
    await expect(block.getByRole('heading', { name: 'Як перевірити авто перед купівлею' })).toBeVisible();
    await expect(block.getByRole('listitem')).toHaveCount(tips.split('\n').filter((l) => l.trim()).length);
  });

  test('with empty settings there is no block', async ({ page }) => {
    test.skip(tips.trim() !== '', 'советы заполнены');
    await page.goto(`/local/${listingId}`);
    await expect(page.getByTestId('listing-check-tips')).toHaveCount(0);
  });
});
