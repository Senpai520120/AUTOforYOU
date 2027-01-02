/**
 * E2E: profile, "My data" export, account deletion with a cancellation period (task 1.8, 23-P13).
 *
 * A separate new user for each test (registration via API, honeypot captcha of the e2e stack).
 * Final anonymization after the cancellation period is checked by the Django test of the
 * anonymize_due_accounts task, not by Playwright.
 */
import fs from 'fs';
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { registerViaApi } from './helpers/captcha';
import { e2ePassword } from './helpers/password';
import { sectionFlags } from '../lib/sections';
import { LoginPage } from './pages/LoginPage';

test.use({ storageState: { cookies: [], origins: [] } });

async function uiLogin(page: Page, email: string, password: string) {
  const loginPage = new LoginPage(page);
  await loginPage.goto();
  await loginPage.login(email, password);
  await expect(page).toHaveURL(/\/me$/);
}

test('an account without a password is told how to set one instead of being asked for it', async ({ page, request, uniqueEmail }) => {
  const password = e2ePassword();
  await registerViaApi(request, uniqueEmail, password);
  // Such an account is made by signing up through Google, which the e2e stack does not have.
  await page.route('**/api/v1/auth/profile/', async (route) => {
    const real = await route.fetch();
    await route.fulfill({ response: real, json: { ...(await real.json()), has_password: false } });
  });
  await uiLogin(page, uniqueEmail, password);
  await page.goto('/me/data');
  await expect(page.getByRole('main').getByRole('link', { name: '«Забули пароль?»' })).toHaveAttribute('href', '/password-reset');
  await expect(page.getByLabel('Пароль', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Видалити акаунт' })).toHaveCount(0);
});

test.describe('Profile /me/profile', () => {
  test('success: first name, last name and phone are saved after reload', async ({ page, request, uniqueEmail }) => {
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);
    await page.getByRole('main').getByRole('link', { name: /^Профіль/ }).click();
    await expect(page).toHaveURL(/\/me\/profile$/);

    await page.getByLabel('Ім\'я').fill('Олена');
    await page.getByLabel('Прізвище').fill('Коваль');
    await page.getByLabel('Телефон').fill('+380501234567');
    await page.getByRole('button', { name: 'Зберегти' }).click();
    await expect(page).toHaveURL(/\/me$/);
    await expect(page.getByTestId('flash-message')).toHaveText('Зміни збережено');
    await expect(page.getByRole('main').getByRole('heading', { level: 1, name: 'Олена' })).toBeVisible();

    // Once: neither Back, nor coming here again, nor a reload repeats it.
    await page.goBack();
    await expect(page).toHaveURL(/\/me\/profile$/);
    await expect(page.getByTestId('flash-message')).toHaveCount(0);
    await page.goForward();
    await expect(page).toHaveURL(/\/me$/);
    await expect(page.getByTestId('flash-message')).toHaveCount(0);
    await page.reload();
    await expect(page.getByRole('main').getByRole('heading', { level: 1, name: 'Олена' })).toBeVisible();
    await expect(page.getByTestId('flash-message')).toHaveCount(0);

    await page.goto('/me/profile');
    await expect(page.getByLabel('Ім\'я')).toHaveValue('Олена');
    await expect(page.getByLabel('Прізвище')).toHaveValue('Коваль');
    await expect(page.getByLabel('Телефон')).toHaveValue('50 123 45 67');
  });

  test('error: phone has too few digits — field error, no request', async ({ page, request, uniqueEmail }) => {
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);
    await page.goto('/me/profile');
    await page.getByLabel('Телефон').fill('050 123');
    await expectNoRequest(
      page,
      (r) => r.method() === 'PATCH' && r.url().includes('/api/v1/auth/profile/'),
      () => page.getByRole('button', { name: 'Зберегти' }).click(),
    );
    await expect(page.getByText('Додайте ще 4 цифри.')).toBeVisible();
    await expect(page.getByLabel('Телефон')).toHaveAttribute('aria-invalid', 'true');
    await expect(page).toHaveURL(/\/me\/profile$/);
  });

  test('the bottom of the profile leads to the cabinet and, while posting is open, to the listings', async ({ page, request, uniqueEmail }) => {
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);
    const flags = sectionFlags(await (await request.get('/api/v1/site-settings/')).json());
    await page.goto('/me/profile');
    const next = page.getByRole('navigation', { name: 'Далі' });
    await expect(next.getByRole('link', { name: 'Мої оголошення' })).toHaveCount(flags.social ? 1 : 0);
    await next.getByRole('link', { name: 'До кабінету' }).click();
    await expect(page).toHaveURL(/\/me$/);
  });
});

test.describe('My data /me/data', () => {
  test('success: «Завантажити мої дані» returns JSON with own email', async ({ page, request, uniqueEmail }) => {
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);
    await page.getByRole('main').getByRole('link', { name: /Мої дані/ }).click();
    await expect(page).toHaveURL(/\/me\/data$/);

    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: 'Завантажити мої дані' }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^autoforyou-data-\d{4}-\d{2}-\d{2}\.json$/);
    const file = await download.path();
    const data = JSON.parse(fs.readFileSync(file!, 'utf-8')) as { profile: { email: string }; consents: unknown[] };
    expect(data.profile.email).toBe(uniqueEmail);
    expect(data.consents.length).toBeGreaterThan(0);
  });

  test('success: deletion with password → logout, banner on next login, cancellation works', async ({ page, request, uniqueEmail }) => {
    test.setTimeout(90_000);
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);
    await page.goto('/me/data');

    await page.getByLabel('Пароль').fill(password);
    await page.getByLabel('Я розумію, що після періоду скасування дані не повернути').check();
    await page.getByRole('button', { name: 'Видалити акаунт' }).click();

    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByTestId('flash-message')).toContainText('Видалення акаунта заплановано');
    // Session revoked: the cabinet requires login.
    await page.goto('/me');
    await expect(page).toHaveURL(/\/login/);

    await uiLogin(page, uniqueEmail, password);
    await expect(page.getByTestId('deletion-banner')).toContainText('Акаунт буде видалено');
    await page.getByTestId('deletion-banner').getByRole('link', { name: 'Скасувати видалення' }).click();
    await expect(page).toHaveURL(/\/me\/data$/);
    await page.getByRole('button', { name: 'Скасувати видалення' }).click();
    await expect(page.getByTestId('deletion-scheduled')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Видалити акаунт' })).toBeVisible();

    await page.goto('/me');
    await expect(page.getByRole('main').getByRole('link', { name: /Мої дані/ })).toBeVisible();
    await expect(page.getByTestId('deletion-banner')).toHaveCount(0);
  });

  test('bypass: without password and confirmation the button is disabled; wrong password — error text, account alive', async ({ page, request, uniqueEmail }) => {
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);
    await page.goto('/me/data');

    const button = page.getByRole('button', { name: 'Видалити акаунт' });
    await expect(button).toBeDisabled();
    await page.getByLabel('Пароль').fill('wrong-password-123');
    await expect(button).toBeDisabled(); // without «Я розумію…»
    await page.getByLabel('Я розумію, що після періоду скасування дані не повернути').check();
    await expect(button).toBeEnabled();
    await button.click();
    await expect(page.getByTestId('delete-error')).toHaveText('Невірний пароль.');

    // Account is not scheduled for deletion and the session is alive.
    await page.goto('/me');
    await expect(page).toHaveURL(/\/me$/);
    await expect(page.getByTestId('deletion-banner')).toHaveCount(0);
  });
});
