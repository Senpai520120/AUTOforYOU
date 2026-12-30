/**
 * E2E: a calculation shared by link (9.24, 10.14) - opens on another device as it was saved, until revoked.
 */
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] }, permissions: ['clipboard-read', 'clipboard-write'] });

test('guest shares a calculation, opens it in a clean browser and revokes it', async ({ page, browser, calculatorPage }) => {
  await calculatorPage.goto();
  await calculatorPage.calculate();
  const total = await page.getByTestId('calc-total-usd').innerText();
  await page.getByRole('button', { name: 'Скопіювати посилання на розрахунок' }).click();
  await expect(page.getByText('Посилання скопійовано.')).toBeVisible();
  await expect(page.getByTestId('share-guest-note')).toContainText('Посилання діє до');
  const url = await page.evaluate(() => navigator.clipboard.readText());
  expect(new URL(url).pathname).toBe('/shared-calculation');

  const other = await browser.newContext({ storageState: { cookies: [], origins: [] } });
  const friend = await other.newPage();
  await friend.goto(url);
  await expect(friend.getByTestId('calc-total-usd')).toHaveText(total);
  await expect(friend.getByTestId('calc-estimate-badge')).toBeVisible();
  await expect(friend.getByTestId('shared-dates')).toContainText('Тарифи на');
  await expect(friend.getByTestId('calc-exclusions').getByRole('listitem').first()).toBeVisible();
  await expect(friend.locator('meta[name="robots"]')).toHaveAttribute('content', /noindex/);

  await page.getByRole('button', { name: 'Відкликати посилання' }).click();
  await expect(page.getByText('Посилання відкликано')).toBeVisible();
  await friend.reload();
  await expect(friend.getByText('Розрахунок не знайдено')).toBeVisible();
  await other.close();
});

// The email letter still carries the calculator address with the inputs (10.14).
test('a link with input data immediately shows the calculation', async ({ page }) => {
  await page.goto('/calculator?auction_price_usd=5000&engine_cc=2000&fuel_type=petrol&vehicle_year=2019&show=1');
  await expect(page.getByTestId('calc-result')).toBeVisible();
  await expect(page.getByLabel('Ціна аукціону ($)')).toHaveValue('5000');
});

test('expired access: the owner still gets the link after the session is renewed', async ({ page, loginPage, header, calculatorPage }) => {
  await loginPage.goto();
  await loginPage.login('seller@e2e.test');
  await expect(page).toHaveURL(/\/me$/);
  await expect(header.accountButton).toBeVisible();
  await calculatorPage.goto();
  await calculatorPage.calculate();
  await page.context().clearCookies({ name: 'access' });

  await page.getByRole('button', { name: 'Скопіювати посилання на розрахунок' }).click();
  await expect(page.getByText('Посилання скопійовано.')).toBeVisible();
  // A user's link has no term, so the guest note would mean the calculation was not theirs.
  await expect(page.getByTestId('share-guest-note')).toHaveCount(0);
});
