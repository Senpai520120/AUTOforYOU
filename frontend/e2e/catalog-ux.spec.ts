/**
 * E2E UX of the catalog /ua on desktop: additional filters behind a button (Hick's law),
 * sorting next to the results is applied immediately (Jakob's law).
 */
import { test, expect } from './fixtures';

type Flags = { c2c_enabled: boolean };
let flags: Flags;

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const res = await ctx.get('/api/v1/site-settings/');
  expect(res.status()).toBe(200);
  flags = await res.json();
  await ctx.dispose();
});

test.describe('Catalog /ua: filter and sort UX', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!flags.c2c_enabled, 'C2C вимкнено (E2E_C2C=off)');
    await page.setViewportSize({ width: 1280, height: 900 });
  });

  test('additional filters collapsed, expanded by a button and automatically by URL', async ({ page }) => {
    await page.goto('/ua');
    const fuel = page.getByLabel('Тип палива', { exact: true });
    const more = page.getByRole('button', { name: 'Більше фільтрів', exact: true });
    await expect(fuel).toBeHidden();
    await expect(more).toHaveAttribute('aria-expanded', 'false');
    await more.click();
    await expect(more).toHaveAttribute('aria-expanded', 'true');
    await expect(fuel).toBeVisible();

    await page.goto('/ua?fuel_type=diesel');
    await expect(page.getByRole('button', { name: 'Більше фільтрів (1)', exact: true })).toHaveAttribute('aria-expanded', 'true');
    await expect(page.getByLabel('Тип палива', { exact: true })).toBeVisible();
  });

  test('a tap on a card shows that the page is loading until the server answers', async ({ page }) => {
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    // The navigation asks for the server component payload of the listing: hold it back.
    await page.route(/\/local\/\d+(\?|$)/, async (route) => { await held; await route.continue(); });
    await page.goto('/ua');
    const link = page.locator('a[data-card-link]').first();
    const href = await link.getAttribute('href');
    await link.click();
    await expect(page.getByTestId('link-pending')).toBeVisible();
    release();
    await expect(page).toHaveURL(new RegExp(`${href}$`));
    await expect(page.getByTestId('link-pending')).toHaveCount(0);
  });

  test('card — one link to the listing, a click on the price also opens it', async ({ page }) => {
    await page.goto('/ua');
    const card = page.locator('article').filter({ has: page.locator('a[href^="/local/"]') }).first();
    // One link per card (no second link on the photo), named by the car.
    await expect(card.locator('a[href^="/local/"]')).toHaveCount(1);
    const href = await card.locator('a[href^="/local/"]').getAttribute('href');
    // The title link stretches over the card: a click on the price lands on the same page.
    await card.scrollIntoViewIfNeeded();
    const price = (await card.locator('.text-2xl').first().boundingBox())!;
    await page.mouse.click(price.x + price.width / 2, price.y + price.height / 2);
    await expect(page).toHaveURL(new RegExp(`${href}$`));
  });

  test('sorting is applied immediately without «Застосувати»', async ({ page }) => {
    await page.goto('/ua');
    await page.getByLabel('Сортування', { exact: true }).selectOption('price');
    await expect(page).toHaveURL(/ordering=price/);
  });
});
