/**
 * E2E: вхід і вихід (23-P1, 23-P3).
 * Пароль — тільки з E2E_PASSWORD (той самий, з яким виконано e2e_seed).
 */
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import { e2ePassword } from './helpers/password';

const GUEST = { cookies: [], origins: [] };

test.describe('Вхід (23-P1)', () => {
  test.use({ storageState: GUEST });

  test('вірний пароль → /me, у шапці «Вийти» і email', async ({ page, loginPage, header }) => {
    await loginPage.goto();
    await loginPage.login('seller@e2e.test');

    await expect(page).toHaveURL(/\/me$/);
    await expect(header.logoutButton).toBeVisible();
    await expect(page.getByText('seller@e2e.test').first()).toBeVisible();
    // Сесія — тільки httpOnly-cookie (задача 1.4).
    expect(await page.evaluate(() => localStorage.getItem('access'))).toBeNull();
    expect(await cookieNames(page)).toContain('access');
  });

  test('невірний пароль → повідомлення, лишаємось на /login, токена немає', async ({ page, loginPage }) => {
    await loginPage.goto();
    const response = await loginPage.login('seller@e2e.test', `${e2ePassword()}-wrong`);
    expect(response.status()).toBe(401);

    await expect(loginPage.wrongCredentials).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
    expect(await cookieNames(page)).not.toContain('access');
    expect(await cookieNames(page)).not.toContain('refresh');
  });
});

test.describe('Вихід (23-P3)', () => {
  // Власний вхід, а не storageState seller: вихід відкликає refresh на сервері,
  // і спільний стан інших тестів зламався б.
  test.use({ storageState: GUEST });

  test.beforeEach(async ({ page }) => {
    const login = await page.request.post('/api/v1/auth/token/', {
      data: { email: 'seller@e2e.test', password: e2ePassword() },
    });
    expect(login.status()).toBe(200);
  });

  test('після «Вийти» /me веде на /login, cookie сесії видалено', async ({ page, header }) => {
    await page.goto('/me');
    await expect(page.getByText('seller@e2e.test').first()).toBeVisible();

    await header.logoutButton.click();
    await expect(header.loginLink).toBeVisible();

    expect(await cookieNames(page)).not.toContain('access');
    expect(await cookieNames(page)).not.toContain('refresh');

    await page.goto('/me');
    await expect(page).toHaveURL(/\/login/);
  });
  // Відкликання refresh після виходу (08-S2) — e2e/auth-cookie.spec.ts, 23-P3.
});

async function cookieNames(page: Page): Promise<string[]> {
  return (await page.context().cookies()).map((c) => c.name);
}
