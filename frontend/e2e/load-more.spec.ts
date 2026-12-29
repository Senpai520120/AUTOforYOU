/**
 * E2E: «Показати ще» in the account (usePaginatedList). The list is a mocked API with state: 21+ own ads
 * are not in the seed, and creating them via the API is not allowed by the active listings limit.
 */
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

const PAGE_SIZE = 20; // REST_FRAMEWORK.PAGE_SIZE
const TOTAL = PAGE_SIZE + 1;

/** Paginates over a mutable array like DRF does; DELETE removes the row, so the later rows shift up. */
async function mockMyListings(page: Page) {
  let rows = Array.from({ length: TOTAL }, (_, i) => ({
    id: 9001 + i, make: 'Mock', model: `Row${i + 1}`, year: 2020, status: 'pending', price: '1000.00', currency: 'USD',
    city_name: 'Київ', region_name: 'Київська', mileage_km: 1000, expires_at: null, promoted_until: null,
    created_at: '2026-01-01T00:00:00Z', images: [], photos_count: 9, can_renew: false,
  }));
  await page.route(/\/api\/v1\/local\/my-listings\/(\?|$)/, async (route) => {
    const number = Number(new URL(route.request().url()).searchParams.get('page') ?? '1');
    const end = number * PAGE_SIZE;
    await route.fulfill({ json: {
      count: rows.length, previous: null, results: rows.slice(end - PAGE_SIZE, end),
      next: end < rows.length ? `http://localhost/api/v1/local/my-listings/?page=${number + 1}` : null,
    } });
  });
  await page.route(/\/api\/v1\/local\/listings\/\d+\/$/, async (route) => {
    if (route.request().method() !== 'DELETE') return route.fallback();
    const id = Number(new URL(route.request().url()).pathname.split('/').at(-2));
    rows = rows.filter((r) => r.id !== id);
    await route.fulfill({ status: 204 });
  });
}

const row = (page: Page, n: number) => page.getByRole('link', { name: `Mock Row${n} 2020`, exact: true });

test.describe('«Мої оголошення»: more than one page', () => {
  test.use({ storageState: storageStatePath('lifecycle') });

  test.beforeEach(async ({ page, request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
    await mockMyListings(page);
    await page.goto('/me/local-listings');
    await expect(row(page, 1)).toBeVisible();
  });

  test('success: «Показати ще» adds the rest, the button disappears', async ({ page }) => {
    await expect(row(page, TOTAL)).toHaveCount(0);
    await page.getByRole('button', { name: 'Показати ще' }).click();
    await expect(row(page, TOTAL)).toBeVisible();
    await expect(row(page, 1)).toHaveCount(1);
    await expect(page.getByRole('button', { name: 'Показати ще' })).toHaveCount(0);
  });

  test('bypass: after a row is deleted, the next one is not lost', async ({ page }) => {
    await page.getByRole('button', { name: 'Видалити', exact: true }).first().click();
    await page.getByRole('button', { name: 'Видалити оголошення' }).click();
    await expect(row(page, 1)).toHaveCount(0);
    await page.getByRole('button', { name: 'Показати ще' }).click();
    await expect(row(page, TOTAL)).toBeVisible();
    await expect(page.getByRole('link', { name: /^Mock Row\d+ 2020$/ })).toHaveCount(TOTAL - 1);
  });
});
