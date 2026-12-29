/**
 * E2E: the «Розмитнення: двигун × рік» table (12.2) — in the server HTML, with the same figures as the API.
 */
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] } });

interface Table {
  years: number[];
  rows: { customs_uah: string[] }[];
  diesel_rows: { customs_uah: string[] }[];
}

const digits = (text: string) => text.replace(/\D/g, '');

test('table is in the HTML without JS and shows the same figures as the API', async ({ browser, request }) => {
  const response = await request.get('/api/v1/pricing/price-table/');
  expect(response.status()).toBe(200);
  const { table } = await response.json() as { table: Table };
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto('/calculator');
  await expect(page.getByRole('heading', { name: 'Розмитнення: двигун × рік' })).toBeVisible();
  await expect(page.getByTestId('price-table-note')).toContainText(/аукціоні \$5\s000, курс [\d,]+ грн за \$/);
  for (const [name, rows] of [['Розмитнення, бензин', table.rows], ['Розмитнення, дизель', table.diesel_rows]] as const) {
    const cell = page.getByRole('table', { name }).getByRole('cell').first();
    await expect.poll(async () => digits(await cell.innerText())).toBe(String(Math.round(Number(rows[0].customs_uah[0]))));
  }
  await context.close();
});

test('the model page shows the table only for its fuel type', async ({ page }) => {
  await page.goto('/prigon/e2e-toyota-camry');
  await expect(page.getByRole('table', { name: 'Розмитнення, бензин' })).toBeVisible();
  await expect(page.getByRole('table', { name: 'Розмитнення, дизель' })).toHaveCount(0);
});

test('@mobile table scrolls within its own block, the page does not widen', async ({ page }) => {
  await page.goto('/calculator');
  await expect(page.getByRole('region', { name: 'Розмитнення, бензин' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
});
