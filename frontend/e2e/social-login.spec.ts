/**
 * Sign-in through Google and Telegram (task 9.68). The stack has both providers off; the buttons are shown
 * with a mocked /auth/config/. No provider is contacted: the start routes are never followed.
 */
import { test, expect } from './fixtures';

const GOOGLE = 'Увійти через Google';
const TELEGRAM = 'Увійти через Telegram';
const MIN_TARGET_PX = 44; // WCAG 2.5.5, the project's minimum touch target

for (const path of ['/login', '/register']) {
  test(`${path}: кнопок немає, поки вхід вимкнений`, async ({ page }) => {
    const config = page.waitForResponse('**/api/v1/auth/config/');
    await page.goto(path);
    await config;
    await expect(page.getByRole('link', { name: GOOGLE })).toHaveCount(0);
    await expect(page.getByRole('link', { name: TELEGRAM })).toHaveCount(0);
  });

  test(`${path}: кнопки ведуть на start із поверненням на next @mobile`, async ({ page }) => {
    await page.route('**/api/v1/auth/config/', async route => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: {
          ...await response.json(),
          google_login_url: '/api/v1/auth/external/google/start/',
          telegram_login_url: '/api/v1/auth/external/telegram/start/',
        },
      });
    });
    await page.goto(`${path}?next=%2Fsell`);
    for (const [name, provider] of [[GOOGLE, 'google'], [TELEGRAM, 'telegram']]) {
      const button = page.getByRole('link', { name });
      await expect(button).toHaveAttribute('href', `/api/v1/auth/external/${provider}/start/?next=%2Fsell`);
      expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(MIN_TARGET_PX);
    }
  });
}

test('/login explains the refusal of external login', async ({ page }) => {
  await page.goto('/login?auth_error=not_allowed&provider=google');
  await expect(page.getByRole('alert').filter({ hasText: 'Увійти через Google у цей акаунт не можна' }))
    .toBeVisible();
  await page.goto('/login?auth_error=no_account&provider=telegram');
  await expect(page.getByRole('alert').filter({ hasText: 'Акаунта з цим Telegram ще немає' })).toBeVisible();
});

test('/register/google without confirmation from Google does not show the form', async ({ page }) => {
  await page.route('**/api/v1/auth/external/google/signup/', route => route.fulfill({
    status: 400, json: { detail: 'Час на реєстрацію минув.' },
  }));
  await page.goto('/register/google');
  await expect(page.getByRole('alert').filter({ hasText: 'Час на реєстрацію минув.' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Зареєструватися' })).toHaveCount(0);
});
