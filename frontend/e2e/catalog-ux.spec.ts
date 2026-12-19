/**
 * E2E UX каталогу /ua на десктопі: додаткові фільтри за кнопкою (закон Хіка),
 * сортування поруч із результатами застосовується одразу (закон Якоба).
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

test.describe('Каталог /ua: UX фільтрів і сортування', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!flags.c2c_enabled, 'C2C вимкнено (E2E_C2C=off)');
    await page.addInitScript(() => window.localStorage.setItem('cookie_consent', 'necessary'));
    await page.setViewportSize({ width: 1280, height: 900 });
  });

  test('додаткові фільтри згорнуті, розкриваються кнопкою і автоматично за URL', async ({ page }) => {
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

  test('картка — одне посилання на оголошення, клік по ціні теж відкриває його', async ({ page }) => {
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

  test('сортування застосовується одразу без «Застосувати»', async ({ page }) => {
    await page.goto('/ua');
    await page.getByLabel('Сортування', { exact: true }).selectOption('price');
    await expect(page).toHaveURL(/ordering=price/);
  });
});
