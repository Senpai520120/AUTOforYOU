/**
 * E2E: audit of the calculator and catalog (task 2.17: E10 calculation date, B6 price filter).
 * Negative checks go via the API (request) and check the code and error key; UI — that the page is alive.
 */
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] } });

const CALC = '/api/v1/pricing/calculate/';
/** Date in Europe/Kyiv (like localdate on the backend), with a day offset. en-CA gives YYYY-MM-DD. */
const isoDate = (offsetDays: number) => {
  const fmt = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Kyiv' });
  return fmt.format(new Date(Date.now() + offsetDays * 86_400_000));
};
const payload = (calculation_date: string) => ({
  auction_price_usd: '5000', engine_cc: 2000, fuel_type: 'petrol', vehicle_year: 2018, calculation_date,
});

test('calculation for the current date passes', async ({ request }) => {
  const res = await request.post(CALC, { data: payload(isoDate(0)) });
  expect(res.status()).toBe(201);
});

test('calculation date in the future — 400 and no rates in the response', async ({ request }) => {
  const res = await request.post(CALC, { data: payload(isoDate(2)) });
  expect(res.status()).toBe(400);
  expect(await res.json()).toEqual({ calculation_date: ['Дата не може бути в майбутньому'] });
});

test('catalog API: invalid price — 400 with the parameter key, not 500', async ({ request }) => {
  for (const [param, bad] of [['price_min', 'abc'], ['price_max', '1e999'], ['price_max', '--']]) {
    const res = await request.get('/api/v1/local/listings/', { params: { [param]: bad } });
    expect(res.status(), `${param}=${bad}`).toBe(400);
    expect(Object.keys(await res.json()), `${param}=${bad}`).toEqual([param]);
  }
});

test('/ua?price_min=abc does not give a white screen', async ({ page }) => {
  const resp = await page.goto('/ua?price_min=abc');
  expect(resp?.status()).toBe(200);
  await expect(page.locator('body')).not.toContainText('Application error');
  await expect(page.getByTestId('ua-filter-error')).toContainText('Некоректні параметри фільтра');
  await expect(page.getByRole('link', { name: 'Скинути фільтри' })).toBeVisible();
});
