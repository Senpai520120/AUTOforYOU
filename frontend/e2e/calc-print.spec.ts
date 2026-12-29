/**
 * E2E: «Зберегти як PDF» (9.24) - the printed sheet of a calculation, on the calculator and on a shared link.
 */
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] }, permissions: ['clipboard-read', 'clipboard-write'] });

const MARK = 'Орієнтовний розрахунок, не публічна оферта.';

/** Pages of the PDF the browser would save (Chromium only). */
async function pdfPages(page: Page) {
  const pdf = await page.pdf({ preferCSSPageSize: true });
  return pdf.toString('latin1').match(/\/Type\s*\/Page[^s]/g)?.length ?? 0;
}

/** What must and must not be on paper, whatever page the sheet is printed from. */
async function expectSheetOnly(page: Page) {
  await expect(page.getByTestId('print-note')).toContainText(MARK);
  await expect(page.getByTestId('print-note')).toContainText('грн за $');
  await expect(page.getByTestId('calc-vehicle')).toContainText('двигун 2000 см³');
  await expect(page.getByTestId('calc-total-usd')).toBeVisible();
  await expect(page.getByRole('banner')).toBeHidden();
  await expect(page.getByRole('contentinfo')).toBeHidden();
  await expect(page.getByRole('button', { name: 'Зберегти як PDF' })).toBeHidden();
  await expect(page.locator('form:visible, button:visible, input:visible')).toHaveCount(0);
}

test('guest saves a calculation to PDF: one A4 sheet without menu, buttons and forms', async ({ page, calculatorPage }) => {
  await page.addInitScript(() => {
    window.print = () => { document.body.dataset.printed = 'yes'; };
  });
  await calculatorPage.goto();
  await calculatorPage.calculate();
  await expect(page.getByTestId('print-note')).toBeHidden();
  await page.getByRole('button', { name: 'Зберегти як PDF' }).click();
  await expect(page.locator('body')).toHaveAttribute('data-printed', 'yes');

  await page.getByRole('button', { name: 'Скопіювати посилання на розрахунок' }).click();
  await expect(page.getByText('Посилання скопійовано.')).toBeVisible();
  const url = await page.evaluate(() => navigator.clipboard.readText());

  await page.emulateMedia({ media: 'print', colorScheme: 'dark' });
  await expectSheetOnly(page);
  await expect(page.getByTestId('print-note')).toContainText(url);
  await expect(page.getByTestId('calc-total-usd')).toHaveCSS('color', 'rgb(0, 0, 0)');
  expect(await pdfPages(page)).toBe(1);

  await page.emulateMedia({ media: 'screen', colorScheme: 'light' });
  await page.getByRole('button', { name: 'Відкликати посилання' }).click();
  await expect(page.getByText('Посилання відкликано')).toBeVisible();
  await page.emulateMedia({ media: 'print' });
  await expect(page.getByTestId('print-note')).not.toContainText('shared-calculation');

  // The sheet of a shared link carries its own address.
  await page.emulateMedia({ media: 'screen' });
  await page.getByRole('button', { name: 'Скопіювати посилання на розрахунок' }).click();
  await expect(page.getByText('Посилання скопійовано.')).toBeVisible();
  const shared = await page.evaluate(() => navigator.clipboard.readText());
  await page.goto(shared);
  await expect(page.getByTestId('shared-calculation')).toBeVisible();
  await page.emulateMedia({ media: 'print' });
  await expectSheetOnly(page);
  await expect(page.getByTestId('print-note')).toContainText(shared);
  expect(await pdfPages(page)).toBe(1);
});

test('a revoked or false link does not offer PDF', async ({ page }) => {
  await page.goto('/shared-calculation#no-such-token');
  await expect(page.getByText('Розрахунок не знайдено')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Зберегти як PDF' })).toHaveCount(0);
});
