/**
 * E2E: dates are shown in Kyiv time, wherever the visitor is (10.33). The API response is mocked: we need a
 * time
 * when it is already the next day in Kyiv.
 */
import { test, expect, storageStatePath } from './fixtures';

test.use({ storageState: storageStatePath('buyer'), timezoneId: 'America/New_York' });

test('calculation at 01:30 Kyiv time has the Kyiv date and time in a browser in New York', async ({ page }) => {
  await page.route(/\/api\/v1\/auth\/me\/calculations\//, (route) => route.fulfill({ json: {
    count: 1, next: null, previous: null,
    results: [{
      id: 1, created_at: '2026-12-20T23:30:00Z', total_usd: '10000.00', total_uah: '415000.00',
      breakdown: { auction_price_usd: '5000.00', ocean_freight_usd: '900.00', customs_total_uah: '90000.00' },
    }],
  } }));
  await page.goto('/me/calculations');
  await expect(page.getByText('21.12.2026, 01:30', { exact: true })).toBeVisible();
});
