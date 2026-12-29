/**
 * E2E (9.13): the seller's statistics of an ad. The numbers themselves are covered by Django tests;
 * here - the way to the page, its table and who is let in.
 */
import type { APIRequestContext } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

async function sellerAdId(seller: APIRequestContext): Promise<number> {
  const body = await (await seller.get('/api/v1/local/my-listings/?section=current')).json();
  expect((body.results as { id: number }[]).length).toBeGreaterThan(0);
  return body.results[0].id;
}

test.describe('Listing statistics', () => {
  test.beforeEach(async ({ request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
  });

  test.describe('seller', () => {
    test.use({ storageState: storageStatePath('seller') });

    test('success: from the account to the page with numbers, periods switch @mobile', async ({ page, api }) => {
      const id = await sellerAdId(await api('seller'));
      await page.goto('/me/local-listings');
      // By address: several cards carry the same link text.
      await page.locator(`a[href="/me/local-listings/${id}/stats"]`).click();
      await expect(page.getByRole('heading', { level: 1, name: 'Статистика оголошення' })).toBeVisible();
      await expect(page.getByTestId('stat-views')).toBeVisible();
      await expect(page.getByRole('table').getByRole('row')).toHaveCount(8); // the header and 7 days
      await page.getByRole('button', { name: '30 днів' }).click();
      await expect(page.getByRole('table').getByRole('row')).toHaveCount(31);
      await expect.poll(() => page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      )).toBeLessThanOrEqual(0);
    });
  });

  test.describe('other user', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('bypass: another user does not see the numbers', async ({ page, api }) => {
      const id = await sellerAdId(await api('seller'));
      await page.goto(`/me/local-listings/${id}/stats`);
      await expect(page.getByRole('alert').filter({ hasText: 'Не знайдено' })).toBeVisible();
      await expect(page.getByTestId('stat-views')).toHaveCount(0);
    });
  });

  test('bypass: the guest is sent to login', async ({ page, api }) => {
    const id = await sellerAdId(await api('seller'));
    await page.goto(`/me/local-listings/${id}/stats`);
    await expect(page).toHaveURL(/\/login\?next=/);
  });
});
