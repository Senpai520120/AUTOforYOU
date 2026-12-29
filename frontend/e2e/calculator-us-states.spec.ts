/**
 * E2E (2.20): the US delivery depends on the state of the auction yard.
 * Data: e2e_seed maps NJ and MN to two test regions with different tariffs; TX has none.
 */
import type { Page, Request } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';

const CALCULATE = (r: Request) => r.url().endsWith('/api/v1/pricing/calculate/') && r.method() === 'POST';

test.use({ storageState: { cookies: [], origins: [] } });

async function openForm(page: Page) {
  await page.goto('/calculator');
  await page.locator('#auction_price_usd').fill('5000');
  await page.locator('#engine_cc').selectOption('2000');
  await page.locator('#vehicle_year').fill('2019');
}

async function usLand(page: Page, state: string): Promise<string> {
  await page.locator('#us_state').selectOption(state);
  const [response] = await Promise.all([
    page.waitForResponse((r) => CALCULATE(r.request())),
    page.getByRole('button', { name: 'Розрахувати' }).click(),
  ]);
  expect(response.status()).toBe(201);
  return (await response.json()).breakdown.us_land_usd;
}

test('NJ and MN give different delivery, the region is determined by state', async ({ page }) => {
  await openForm(page);
  const east = await usLand(page, 'NJ');
  await expect(page.getByTestId('us-state-region')).toContainText('[E2E] Схід');
  await expect(page.locator('#auction_location')).toHaveCount(0);
  const midwest = await usLand(page, 'MN');
  expect(Number(east)).not.toBe(Number(midwest));
});

test('state without a tariff: message, calculation request is not sent', async ({ page }) => {
  await openForm(page);
  await page.locator('#us_state').selectOption('TX');
  await expect(page.getByTestId('us-state-no-tariff')).toBeVisible();
  await expectNoRequest(page, CALCULATE, async () => {
    await page.getByRole('button', { name: 'Розрахувати' }).click();
  });
});

test('the estimate route is named until a state is chosen', async ({ page }) => {
  await openForm(page);
  await page.getByRole('button', { name: 'Розрахувати' }).click();
  await expect(page.getByTestId('calc-general-route')).toContainText('без вибору штату');
  await usLand(page, 'NJ');
  await expect(page.getByTestId('calc-general-route')).toHaveCount(0);
});
