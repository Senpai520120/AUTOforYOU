/**
 * E2E: registration to the end (23-P6).
 * Task 1.6: the checkbox «Мені виповнилося 18 років», captcha (honeypot in the e2e stack), instead of
 * /login?registered=1 - the screen «Перевірте пошту».
 */
import { test, expect } from './fixtures';
import { e2ePassword } from './helpers/password';

test.use({ storageState: { cookies: [], origins: [] } });

test.describe('Registration to the end (23-P6)', () => {

  test('registration → «Перевірте пошту» → login → /me with this email', async ({ page, uniqueEmail }) => {
    const password = e2ePassword();
    await page.goto('/register');
    await page.locator('input[type="email"]').fill(uniqueEmail);
    await page.locator('input[type="password"]').first().fill(password);
    await page.locator('input[type="password"]').nth(1).fill(password);
    await page.getByLabel(/Погоджуюсь з/).check();
    await page.getByLabel(/18 років/).check();
    await page.getByRole('button', { name: 'Зареєструватися' }).click();

    await expect(page.getByRole('heading', { name: 'Перевірте пошту' })).toBeVisible();
    await page.getByRole('link', { name: 'Перейти до входу' }).click();
    await expect(page).toHaveURL(/\/login/);

    await page.locator('input[type="email"]').fill(uniqueEmail);
    await page.locator('input[type="password"]').fill(password);
    await page.getByRole('button', { name: 'Увійти' }).click();

    await expect(page).toHaveURL(/\/me$/);
    await expect(page.getByRole('main').getByText(uniqueEmail).first()).toBeVisible();
  });

  test('duplicate email → the same screen «Перевірте пошту», without revealing anything (01-S11)', async ({ page }) => {
    const password = e2ePassword();
    await page.goto('/register');
    await page.locator('input[type="email"]').fill('buyer@e2e.test');
    await page.locator('input[type="password"]').first().fill(password);
    await page.locator('input[type="password"]').nth(1).fill(password);
    await page.getByLabel(/Погоджуюсь з/).check();
    await page.getByLabel(/18 років/).check();

    const registerResponse = page.waitForResponse(
      (r) => r.url().includes('/auth/register/') && r.request().method() === 'POST',
    );
    await page.getByRole('button', { name: 'Зареєструватися' }).click();
    expect((await registerResponse).status()).toBe(201);
    await expect(page.getByRole('heading', { name: 'Перевірте пошту' })).toBeVisible();
  });
});
