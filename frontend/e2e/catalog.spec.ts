/**
 * E2E: import catalog from the USA and the turnkey cost calculator.
 *
 * Run:
 *   docker compose up -d          (from the repository root)
 *   cd frontend && npx playwright test
 */
import { test, expect } from './fixtures';
import { fillCalcForm } from './helpers/calc-form';

// Text of the demo banner heading. Deliberately does not match the text in the footer
// («Тестові тарифи — всі розрахунки є демонстраційними»), otherwise the check for the banner's absence
// would catch the footer and always be false.
const DEMO_BANNER = 'Тестові тарифи — розрахунок демонстраційний';

test.describe('Import catalog from USA @smoke', () => {
  test.fixme('2.8 → module frozen until 2.9/2.10/2.11/3.3: the catalog page responds 200 and renders the heading', async ({ page }) => {
    const resp = await page.goto('/listings');
    expect(resp?.status()).toBe(200);
    await expect(page).toHaveTitle(/AUTOforYOU/);
    await expect(page.getByRole('heading', { name: 'Лоти з аукціонів' })).toBeVisible();
  });

  test.fixme('2.8 → module frozen until 2.9/2.10/2.11/3.3: the demo banner is not shown on the catalog', async ({ page }) => {
    // DemoBanner is rendered only on /calculator and inside CalcBreakdown.
    // This test used to be called «demo banner is visible on catalog page», declared the banner locator and
    // never
    // checked it — it was always green.
    await page.goto('/listings');
    await expect(page.getByText(DEMO_BANNER)).toHaveCount(0);
  });
});

test.describe('Cost calculator', () => {
  // The banner is shown by is_demo from the API (2.6): on seed tariffs (unverified) it is visible.
  test('form contains labeled fields and the demo banner', async ({ page }) => {
    await page.goto('/calculator');
    await expect(page).toHaveTitle(/AUTOforYOU/);

    await expect(page.getByLabel('Ціна аукціону ($)', { exact: true })).toBeVisible();
    await expect(page.getByLabel("Об'єм двигуна, л", { exact: true })).toBeVisible();
    await expect(page.getByLabel('Рік випуску', { exact: true })).toBeVisible();
    await expect(page.getByLabel('Тип палива', { exact: true })).toBeVisible();

    await expect(page.getByText(DEMO_BANNER).first()).toBeVisible();
  });

  test('calculation returns the full cost breakdown', async ({ page }) => {
    await page.goto('/calculator');

    await page.getByLabel('Ціна аукціону ($)', { exact: true }).fill('5000');
    await page.getByLabel("Об'єм двигуна, л", { exact: true }).selectOption('2000');
    await page.getByLabel('Рік випуску', { exact: true }).fill('2018');
    await fillCalcForm(page);
    await page.getByRole('button', { name: 'Розрахувати' }).click();

    // It used to have an if (count > 0) around the click and waitForTimeout(3000):
    // the test was green even if the button did not exist and the calculation did not happen.
    await expect(
      page.getByRole('heading', { name: 'Деталізація вартості «під ключ»' }),
    ).toBeVisible();

    for (const article of [
      'Ціна аукціону',
      'Аукціонний збір',
      'Логістика США',
      'Морський фрахт',
      'Мито 10%',
      'ПДВ 20%',
    ]) {
      await expect(page.getByRole('cell', { name: article, exact: true })).toBeVisible();
    }
    // The percentage of the pension fee comes from applied_rates of the response (2.6), not from the code.
    await expect(page.getByRole('cell', { name: /^Пенсійний збір \d+(\.\d+)?%$/ })).toBeVisible();

    // The total must be a positive number, not a dash.
    const total = page.getByRole('row').filter({ hasText: 'РАЗОМ' });
    await expect(total).toBeVisible();
    await expect(total).not.toContainText('—');
  });
});

test.describe('Error handling', () => {
  test('unknown route returns 404 and a not-found page', async ({ page }) => {
    const resp = await page.goto('/this-page-does-not-exist-xyz');
    expect(resp?.status()).toBe(404);
    await expect(page.getByRole('heading', { name: 'Сторінку не знайдено' })).toBeVisible();
  });
});

test.describe('13.18: fresh listings on the home page', () => {
  test('only from C2C and from the threshold; cards lead to listings, without [DEMO]', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    const list = s.c2c_enabled ? await (await request.get('/api/v1/local/listings/')).json() : { count: 0 };
    const shown = !!s.home_listings_min && list.count >= s.home_listings_min;
    await page.goto('/');
    const feed = page.getByTestId('home-fresh-listings');
    await expect(feed).toHaveCount(shown ? 1 : 0);
    if (!shown) return;
    await expect(feed).not.toContainText('[DEMO]');
    for (const link of await feed.locator('a[data-card-link]').all()) {
      await expect(link).toHaveAttribute('href', /^\/local\/\d+$/);
    }
    expect(await feed.innerHTML()).not.toContain('tel:');
  });
});
