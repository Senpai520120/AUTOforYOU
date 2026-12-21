/**
 * E2E: task 10.36 items 1, 17 — field errors after blur, cleared on the fix; password rules visible up front.
 */
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] } });

test.describe('10.36 forms', () => {
  test('email error waits for blur and clears on the first valid keystroke', async ({ page }) => {
    await page.goto('/login');
    const email = page.getByLabel('Email');
    const error = page.getByTestId('email-error');

    await email.pressSequentially('user.example.com');
    // While typing: field is invalid natively, but no message yet.
    expect(await email.evaluate((el: HTMLInputElement) => el.validity.typeMismatch)).toBe(true);
    await expect(error).toHaveCount(0);

    await email.blur();
    await expect(error).toHaveText('Не вистачає @ в адресі');
    await expect(email).toHaveAttribute('aria-invalid', 'true');

    // Fix without leaving the field: message goes away at once.
    await email.fill('user@example.com');
    await expect(email).toBeFocused();
    await expect(error).toHaveCount(0);
  });

  test('register shows password rules before typing and ticks them off', async ({ page }) => {
    await page.goto('/register');
    const rules = page.getByTestId('password-rules');
    await expect(rules.locator('[data-ok="false"]')).toHaveCount(3);

    await page.getByLabel('Пароль', { exact: true }).fill('12345678');
    await expect(rules.locator('[data-rule="length"]')).toHaveAttribute('data-ok', 'true');
    await expect(rules.locator('[data-rule="not-numeric"]')).toHaveAttribute('data-ok', 'false');

    await page.getByLabel('Пароль', { exact: true }).fill('Kolo-4821x');
    await page.getByLabel('Підтвердити пароль').fill('Kolo-4821y');
    await page.getByLabel('Підтвердити пароль').blur();
    await expect(page.getByTestId('password2-error')).toHaveText('Паролі не збігаються');
    await expect(rules.locator('[data-rule="match"]')).toHaveAttribute('data-ok', 'false');

    await page.getByLabel('Підтвердити пароль').fill('Kolo-4821x');
    await expect(page.getByTestId('password2-error')).toHaveCount(0);
    await expect(rules.locator('[data-ok="true"]')).toHaveCount(3);
  });
});
