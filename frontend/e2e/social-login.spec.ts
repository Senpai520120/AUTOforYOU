/**
 * Sign-in through Google and Telegram (task 9.68). The stack has both providers off; the buttons are shown
 * with a mocked /auth/config/. No provider is contacted: the start routes are never followed.
 */
import { test, expect, storageStatePath } from './fixtures';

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

const TELEGRAM_SIGNUP = '**/api/v1/auth/external/telegram/signup/';
const CONFIRM_BUTTON = 'Підтвердити через Telegram';

test('/register/telegram: consents without an email, then the account is created @mobile', async ({ page }) => {
  await page.route(TELEGRAM_SIGNUP, route => route.request().method() === 'POST'
    ? route.fulfill({ status: 201, json: { next: '/contacts' } })
    : route.fulfill({ json: { email: null, first_name: 'Тарас', next: '/contacts' } }));
  await page.goto('/register/telegram');
  await expect(page.getByRole('heading', { name: 'Реєстрація через Telegram' })).toBeVisible();
  await expect(page.getByText('якщо втратите Telegram, відновити доступ не вдасться')).toBeVisible();
  await expect(page.getByLabel('Email', { exact: true })).toHaveCount(0);
  await expect(page.getByLabel('Ім\'я')).toHaveValue('Тарас');
  await page.getByLabel(/Погоджуюсь з/).check();
  await page.getByLabel('Мені виповнилося 18 років').check();
  const button = page.getByRole('button', { name: 'Зареєструватися' });
  expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(MIN_TARGET_PX);
  const request = page.waitForRequest(r => r.method() === 'POST' && r.url().includes('/external/telegram/signup/'));
  await button.click();
  expect((await request).postDataJSON()).toMatchObject({
    first_name: 'Тарас', agreed_to_terms: true, confirmed_age_18: true,
  });
  await expect(page).toHaveURL(/\/contacts$/);
});

test('/login says that the deletion confirmed in Telegram is scheduled', async ({ page }) => {
  await page.goto('/login?deletion=scheduled');
  await expect(page.getByRole('status').filter({ hasText: 'Видалення акаунта заплановано' })).toBeVisible();
});

test.describe('an account made through Telegram, without an email', () => {
  test.use({ storageState: storageStatePath('buyer') });

  // The account itself is the seeded buyer's; only what the server says about it is replaced.
  test.beforeEach(async ({ page }) => {
    await page.route('**/api/v1/auth/profile/', async route => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: {
          ...await response.json(),
          email: null, is_email_verified: false, has_password: false, telegram_confirmation: true,
        },
      });
    });
    await page.route('**/api/v1/auth/me/identities/', route => route.fulfill({
      json: { has_password: false, methods: [{ provider: 'telegram', connected: true }] },
    }));
    await page.route('**/api/v1/auth/me/email/', route => route.request().method() === 'POST'
      ? route.fulfill({ json: { redirect_url: '/me/security?email_requested=1' } })
      : route.fulfill({ json: { pending: null, has_password: false } }));
  });

  test('/me asks to add an email, not to confirm it', async ({ page }) => {
    await page.goto('/me');
    await expect(page.getByTestId('add-email-banner').getByRole('link', { name: 'Додати email' }))
      .toHaveAttribute('href', '/me/security');
    await expect(page.getByTestId('verify-email-banner')).toHaveCount(0);
  });

  test('/me/security: the email is added through a confirmation in Telegram', async ({ page }) => {
    await page.goto('/me/security');
    const section = page.getByRole('region', { name: 'Додати email' });
    await expect(section.getByLabel('Пароль від акаунту')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Змінити пароль' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Відключити Telegram' })).toHaveCount(0);
    await section.getByLabel('Email').fill('added@e2e.test');
    const request = page.waitForRequest(r => r.method() === 'POST' && r.url().endsWith('/auth/me/email/'));
    await section.getByRole('button', { name: CONFIRM_BUTTON }).click();
    expect((await request).postDataJSON()).toEqual({ new_email: 'added@e2e.test' });
    await expect(page.getByRole('status').filter({ hasText: 'Лист надіслано' })).toBeVisible();
  });

  test('/me/security explains a confirmation by another Telegram', async ({ page }) => {
    await page.goto('/me/security?action=email&auth_error=wrong_account&provider=telegram');
    await expect(page.getByRole('alert').filter({ hasText: 'Це інший Telegram' })).toBeVisible();
    await expect(page.getByRole('alert').filter({ hasText: 'Не вдалося підключити' })).toHaveCount(0);
  });

  test('/me/data: the deletion is confirmed in Telegram, without a password', async ({ page }) => {
    await page.route('**/api/v1/auth/me/delete/telegram/', route => route.fulfill({
      json: { redirect_url: '/login?deletion=scheduled' },
    }));
    await page.goto('/me/data?auth_error=cancelled&provider=telegram');
    await expect(page.getByRole('alert').filter({ hasText: 'Підтвердження в Telegram скасовано.' })).toBeVisible();
    await expect(page.getByLabel('Пароль')).toHaveCount(0);
    const button = page.getByRole('button', { name: CONFIRM_BUTTON });
    await expect(button).toBeDisabled();
    await page.getByLabel('Я розумію, що після періоду скасування дані не повернути').check();
    await button.click();
    await expect(page.getByRole('status').filter({ hasText: 'Видалення акаунта заплановано' })).toBeVisible();
  });
});
