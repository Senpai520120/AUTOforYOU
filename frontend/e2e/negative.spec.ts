/**
 * E2E: negative scenarios.
 *
 * They check that the form does NOT pass incorrect input. Each test
 * confirms not only the absence of a result, but also the reason for the rejection:
 * otherwise the test would be green even when the form was broken completely and
 * was not sent at all.
 */
import { test, expect } from './fixtures';
import type { Page } from '@playwright/test';
import { expectNoRequest } from './helpers/network';

/** A unique email - registration writes to the DB, repeats between runs are not needed. */
const uniqueEmail = () => `e2e-neg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@e2e.test`;

const waitRegisterResponse = (page: Page) =>
  page.waitForResponse(r => r.url().includes('/auth/register/') && r.request().method() === 'POST');

/** The same message composition that the page collects: all error texts joined with '. '. */
const serverErrorText = (data: Record<string, string[] | string>, field: string): string => {
  expect(Object.keys(data), 'відповідь API має містити помилку цього поля').toContain(field);
  const text = Object.values(data).flat().join('. ');
  expect(text.length).toBeGreaterThan(0);
  return text;
};

test.describe('Registration — negative scenarios', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/register');
  });

  test('an invalid email is blocked by the browser', async ({ page }) => {
    const email = page.locator('input[type="email"]');
    await email.fill('не-email');
    await page.locator('input[type="password"]').first().fill('StrongPass123!');
    await page.locator('input[type="password"]').nth(1).fill('StrongPass123!');
    await page.getByLabel(/Погоджуюсь з/).check();
    await page.getByLabel(/18 років/).check();

    await page.getByRole('button', { name: 'Зареєструватися' }).click();

    await expect(page).toHaveURL(/\/register/);
    expect(await email.evaluate((el: HTMLInputElement) => el.validity.typeMismatch)).toBe(true);
  });

  test('passwords that do not match are rejected by the server', async ({ page }) => {
    await page.locator('input[type="email"]').fill(uniqueEmail());
    await page.locator('input[type="password"]').first().fill('StrongPass123!');
    await page.locator('input[type="password"]').nth(1).fill('OtherPass456!');
    await page.getByLabel(/Погоджуюсь з/).check();
    await page.getByLabel(/18 років/).check();

    await page.getByRole('button', { name: 'Зареєструватися' }).click();

    await expect(page.getByText(/Паролі не збігаються/)).toBeVisible();
    await expect(page).toHaveURL(/\/register/);
  });

  test('a repeated registration with the same email does not reveal that the address is taken (01-S11)', async ({ page }) => {
    const email = uniqueEmail();

    const submit = async () => {
      await page.locator('input[type="email"]').fill(email);
      await page.locator('input[type="password"]').first().fill('StrongPass123!');
      await page.locator('input[type="password"]').nth(1).fill('StrongPass123!');
      await page.getByLabel(/Погоджуюсь з/).check();
      await page.getByLabel(/18 років/).check();
      await page.getByRole('button', { name: 'Зареєструватися' }).click();
    };

    const [first] = await Promise.all([waitRegisterResponse(page), submit()]);
    expect(first.status()).toBe(201);
    // Read the body before navigation: after navigation Playwright (since 1.65) discards the body of the old
    // response.
    const firstBody = await first.json();
    await expect(page.getByRole('heading', { name: 'Перевірте пошту' })).toBeVisible();

    await page.goto('/register');
    const [second] = await Promise.all([waitRegisterResponse(page), submit()]);

    // The same 201 and the same screen as for a new email; there is no text about "taken".
    expect(second.status()).toBe(201);
    expect(await second.json()).toEqual(firstBody);
    await expect(page.getByRole('heading', { name: 'Перевірте пошту' })).toBeVisible();
    await expect(page.getByText(/already exists|вже існує|зайнят/i)).toHaveCount(0);
  });

  test('a too simple password is rejected by the Django validator', async ({ page }) => {
    await page.locator('input[type="email"]').fill(uniqueEmail());
    await page.locator('input[type="password"]').first().fill('12345678');
    await page.locator('input[type="password"]').nth(1).fill('12345678');
    await page.getByLabel(/Погоджуюсь з/).check();
    await page.getByLabel(/18 років/).check();

    const [resp] = await Promise.all([
      waitRegisterResponse(page),
      page.getByRole('button', { name: 'Зареєструватися' }).click(),
    ]);

    expect(resp.status()).toBe(400);
    const expected = serverErrorText(await resp.json(), 'password');
    await expect(page).toHaveURL(/\/register/);
    await expect(page.getByText(expected, { exact: true })).toBeVisible();
  });
});

test.describe('Calculator — negative scenarios', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/calculator');
  });

  const RESULT = 'Деталізація вартості «під ключ»';
  const isCalcPost = (r: { url(): string; method(): string }) =>
    r.url().includes('/pricing/calculate/') && r.method() === 'POST';

  /** Click «Розрахувати»: there must be no request to the API (wait window), and no result either. */
  const submitExpectNoCalc = async (page: Page) => {
    await expectNoRequest(page, isCalcPost, async () => {
      await page.getByRole('button', { name: 'Розрахувати' }).click();
    });
    await expect(page.getByRole('heading', { name: RESULT })).toHaveCount(0);
  };

  test('a negative price does not pass', async ({ page }) => {
    const price = page.getByLabel('Ціна аукціону ($)', { exact: true });
    await price.fill('-5000');
    await submitExpectNoCalc(page);
    // The reason is exactly min=0, not that the form does not work at all.
    await expect(page.getByTestId('error-auction_price_usd')).toHaveText("Ціна аукціону не може бути від'ємною.");
  });

  test('a non-numeric price is not sent', async ({ page }) => {
    const price = page.getByLabel('Ціна аукціону ($)', { exact: true });
    await price.fill('десять тисяч');
    await submitExpectNoCalc(page);
    await expect(page.getByTestId('error-auction_price_usd')).toHaveText('Вкажіть число цифрами, наприклад 12 500.');
  });

  test('engine volume above the limit does not pass', async ({ page }) => {
    // The list has no such volume: it can only come with a link.
    await page.goto('/calculator?engine_cc=99999');
    await submitExpectNoCalc(page);
    await expect(page.getByTestId('error-engine_cc')).toHaveText("Об'єм двигуна не може перевищувати 10000 см³.");
  });

  test('release year before 1990 does not pass', async ({ page }) => {
    const year = page.getByLabel('Рік випуску', { exact: true });
    await year.fill('1200');
    await submitExpectNoCalc(page);
    expect(await year.evaluate((el: HTMLInputElement) => el.validity.rangeUnderflow)).toBe(true);
  });

  test('an empty form is not sent', async ({ page }) => {
    const fields = ['Ціна аукціону ($)', "Об'єм двигуна, л", 'Рік випуску'];
    await submitExpectNoCalc(page);

    // After 2.5 the empty fields stay empty (no coercion to 0), so required fires on all three.
    for (const label of fields) {
      const input = page.getByLabel(label, { exact: true });
      await expect(input, label).toHaveValue('');
      expect(await input.evaluate((e: HTMLInputElement) => e.validity.valueMissing), label).toBe(true);
    }
  });
});
