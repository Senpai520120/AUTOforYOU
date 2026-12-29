/**
 * E2E (9.22): a verified dealer imports ads from a CSV file. Parsing, limits, duplicates and drafts are covered by
 * Django tests; here - the screen. The e2e dealer has no verified phone, so the server refuses the upload itself:
 * the successful answers are stubbed.
 */
import { test, expect, storageStatePath } from './fixtures';

const CSV = { name: 'cars.csv', mimeType: 'text/csv', buffer: Buffer.from('make;model\nToyota;Camry\n') };
const ROWS = [
  { row: 2, title: '[E2E] Toyota Camry 2019', status: 'ok', errors: [], listing_id: null },
  {
    row: 3, title: '[E2E] Toyota Camry 1800', status: 'error', listing_id: null,
    errors: [{ column: 'year', message: 'Рік має бути між 1900 та 2027.' }],
  },
];
const ANSWER = { total: 2, ok: 1, unknown_columns: ['salon'], rows: ROWS };

test.describe('Upload listings from CSV', () => {
  test.beforeEach(async ({ request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
  });

  test.describe('dealer', () => {
    test.use({ storageState: storageStatePath('dealer') });

    test('checks the file and creates drafts @mobile', async ({ page }) => {
      await page.route('**/api/v1/local/import/check/', route => route.fulfill({ json: ANSWER }));
      await page.route('**/api/v1/local/import/', route => route.fulfill({
        json: { ...ANSWER, rows: [{ ...ROWS[0], listing_id: 1 }, ROWS[1]] },
      }));
      await page.goto('/me/local-listings');
      await page.getByRole('link', { name: 'Перенести оголошення' }).click();
      await expect(page).toHaveURL('/me/local-listings/import');

      const download = page.waitForEvent('download');
      await page.getByRole('button', { name: 'Завантажити шаблон CSV' }).click();
      expect((await download).suggestedFilename()).toBe('autoforyou-listings.csv');

      await page.getByLabel('Файл CSV').setInputFiles(CSV);
      await page.getByRole('button', { name: 'Перевірити' }).click();
      const result = page.getByRole('region', { name: 'Результат' });
      await expect(result.getByRole('status')).toHaveText('Готові до створення: 1 з 2.');
      await expect(result).toContainText('Ці колонки не використовуються: salon.');
      await expect(result.getByTestId('import-row').nth(1)).toContainText('Рік має бути між');
      await expect.poll(() => page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      )).toBeLessThanOrEqual(0);

      await result.getByRole('checkbox', { name: /Погоджуюсь з/ }).check();
      await result.getByRole('checkbox', { name: /не в розшуку/ }).check();
      await result.getByRole('button', { name: 'Створити чернетки (1)' }).click();
      await expect(result.getByRole('status')).toHaveText('Створено чернеток: 1. Пропущено рядків: 1.');
      await expect(result.getByRole('link', { name: 'Відкрити чернетки' }))
        .toHaveAttribute('href', '/me/local-listings?tab=draft');
    });

    test('without a confirmed phone the file is not accepted', async ({ page }) => {
      await page.goto('/me/local-listings/import');
      await page.getByLabel('Файл CSV').setInputFiles(CSV);
      await page.getByRole('button', { name: 'Перевірити' }).click();
      await expect(page.getByRole('button', { name: /Telegram/ })).toBeVisible();
      await expect(page.getByRole('region', { name: 'Результат' })).toHaveCount(0);
    });
  });

  test.describe('not a dealer', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('does not see the button, and the direct link does not give a form', async ({ page }) => {
      await page.goto('/me/local-listings');
      await expect(page.getByRole('heading', { level: 1, name: 'Мої оголошення' })).toBeVisible();
      await expect(page.getByRole('link', { name: 'Перенести оголошення' })).toHaveCount(0);
      await page.goto('/me/local-listings/import');
      await expect(page.getByText('Завантаження доступне перевіреним дилерам')).toBeVisible();
      await expect(page.getByLabel('Файл CSV')).toHaveCount(0);
    });
  });
});
