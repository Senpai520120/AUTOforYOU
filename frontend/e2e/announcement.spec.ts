/** E2E: the banner above every page (9.31). Its text and link come from e2e_seed, as if typed in the admin. */
import { test, expect } from './fixtures';
import { ONE_LOOK, PAGE_CACHE } from './helpers/timeouts';

test('@mobile the banner is on every page, leads to its link and does not widen the page', async ({ page }) => {
  test.setTimeout(100_000);
  await page.setViewportSize({ width: 390, height: 844 });
  const banner = page.getByRole('complementary', { name: 'Оголошення сайту' });
  await expect(async () => {
    await page.goto('/how-it-works');
    await expect(banner).toBeVisible(ONE_LOOK);
  }).toPass(PAGE_CACHE);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);

  await banner.getByRole('link', { name: '[E2E] Оголошення на всіх сторінках' }).click();
  await expect(page).toHaveURL(/\/calculator$/);
  await expect(banner).toBeVisible();
});
