/**
 * E2E: carVertical partner link in the calculator (task 3.2a).
 * The address comes from the public /api/v1/site-settings/ (CARVERTICAL_PARTNER_URL in the backend .env),
 * so the API response is replaced in the browser: the e2e stack keeps the variable empty, like prod before
 * registration in the program.
 */
import { test, expect } from './fixtures';

const SETTINGS = '**/api/v1/site-settings/';

test.describe('Calculator: carVertical partner link @smoke', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('there is a link with rel=sponsored and a mark when the URL is set', async ({ page }) => {
    await page.route(SETTINGS, async (route) => {
      const resp = await route.fetch();
      const body = await resp.json();
      await route.fulfill({ response: resp, json: { ...body, carvertical_partner_url: 'https://partner.example/ref?id=e2e' } });
    });
    await page.goto('/calculator');
    const link = page.getByRole('link', { name: 'Перевірити авто за VIN (carVertical)' });
    await expect(link).toBeVisible();
    await expect(link).toHaveAttribute('href', 'https://partner.example/ref?id=e2e');
    await expect(link).toHaveAttribute('rel', /sponsored/);
    await expect(link).toHaveAttribute('rel', /noopener/);
    await expect(page.getByTestId('partner-vin-link')).toContainText('партнерське посилання');
  });

  test('empty URL: no block, page without errors', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.route(SETTINGS, async (route) => {
      const resp = await route.fetch();
      const body = await resp.json();
      await route.fulfill({ response: resp, json: { ...body, carvertical_partner_url: '' } });
    });
    const settingsLoaded = page.waitForResponse(SETTINGS);
    await page.goto('/calculator');
    await settingsLoaded;
    await expect(page.getByRole('heading', { name: /Калькулятор вартості/ })).toBeVisible();
    await expect(page.getByTestId('partner-vin-link')).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test('not https (javascript:) is not output', async ({ page }) => {
    await page.route(SETTINGS, async (route) => {
      const resp = await route.fetch();
      const body = await resp.json();
      await route.fulfill({ response: resp, json: { ...body, carvertical_partner_url: 'javascript:alert(1)' } });
    });
    const settingsLoaded = page.waitForResponse(SETTINGS);
    await page.goto('/calculator');
    await settingsLoaded;
    await expect(page.getByRole('heading', { name: /Калькулятор вартості/ })).toBeVisible();
    await expect(page.getByTestId('partner-vin-link')).toHaveCount(0);
  });
});
