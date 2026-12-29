/**
 * E2E: registry block from the open MVS registry on the listing card (task 9.62). API responses are mocked,
 * so the registry is not needed. C2C_ENABLED and MVS_REGISTRY_ENABLED are needed in the stack, otherwise the
 * tests are skipped.
 */
import { test, expect } from './fixtures';

const SUMMARY = {
  available: true, can_see_operations: false, in_registry: true, first_record_year: 2023, operations_count: 2,
  year_matches: true, fuel_matches: false, engine_matches: null, loaded_years: [2023, 2026], slice_date: '2026-08-31',
  source_url: 'https://data.gov.ua/dataset/06779371-308f-42d7-895e-5a39833375f0', license: 'CC BY 4.0',
  license_url: 'https://creativecommons.org/licenses/by/4.0/',
};
const OPERATIONS = {
  vin: 'WVWZZZ1KZAW000001',
  results: [{ date: '2023-05-14', operation: '315', make: 'SKODA', model: 'FABIA', year: 2015, engine_cc: 1197, fuel: 'БЕНЗИН' }],
};

let listingId: number | null = null;
let enabled = false;

test.use({ storageState: { cookies: [], origins: [] } });

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const settings = await (await ctx.get('/api/v1/site-settings/')).json();
  enabled = settings.c2c_enabled === true && settings.mvs_registry_enabled === true;
  if (enabled) listingId = (await (await ctx.get('/api/v1/local/listings/')).json()).results?.[0]?.id ?? null;
  await ctx.dispose();
});

test.beforeEach(() => test.skip(!enabled || listingId === null, 'стек без C2C_ENABLED/MVS_REGISTRY_ENABLED або без оголошень'));

const answer = (body: object) => ({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });

test('buyer sees the summary without dates and VIN @smoke', async ({ page }) => {
  await page.route('**/registry/', (route) => route.fulfill(answer(SUMMARY)));
  await page.goto(`/local/${listingId}`);
  const block = page.getByTestId('mvs-registry');
  await expect(block.getByText('Авто з цим VIN є в реєстрі')).toBeVisible();
  await expect(block.getByText('Перший запис у завантажених даних: 2023 рік')).toBeVisible();
  await expect(block.getByText('Паливо: не збігається з оголошенням')).toBeVisible();
  await expect(block.getByText(/Об’єм двигуна/)).toHaveCount(0);
  await expect(block.getByText(/не означає, що з авто є проблема/)).toBeVisible();
  await expect(block.getByRole('link', { name: 'CC BY 4.0' })).toHaveAttribute('href', SUMMARY.license_url);
  await expect(block.getByRole('button', { name: 'Показати всі операції' })).toHaveCount(0);
});

test('VIN hidden by the seller - only the conclusion', async ({ page }) => {
  const { loaded_years, slice_date, source_url, license, license_url } = SUMMARY;
  await page.route('**/registry/', (route) => route.fulfill(answer(
    { available: true, can_see_operations: false, verdict: 'differs', loaded_years, slice_date, source_url, license, license_url })));
  await page.goto(`/local/${listingId}`);
  const block = page.getByTestId('mvs-registry');
  await expect(block.getByText('Перевірено за реєстром: є розбіжності')).toBeVisible();
  await expect(block.getByText(/Операцій реєстрації/)).toHaveCount(0);
  await expect(block.getByText(/Завантажені роки: 2023, 2026/)).toBeVisible();
});

test('owner opens the list of operations', async ({ page }) => {
  await page.route('**/registry/', (route) => route.fulfill(answer({ ...SUMMARY, can_see_operations: true })));
  await page.route('**/registry/operations/', (route) => route.fulfill(answer(OPERATIONS)));
  await page.goto(`/local/${listingId}`);
  const block = page.getByTestId('mvs-registry');
  await block.getByRole('button', { name: 'Показати всі операції' }).click();
  await expect(block.getByRole('row', { name: /315 SKODA, FABIA, 2015/ })).toBeVisible();
});

test('without a VIN in the listing there is no block', async ({ page }) => {
  await page.route('**/registry/', (route) => route.fulfill(answer({ available: false })));
  const answered = page.waitForResponse('**/registry/');
  await page.goto(`/local/${listingId}`);
  await answered;
  await expect(page.getByTestId('mvs-registry')).toHaveCount(0);
});
