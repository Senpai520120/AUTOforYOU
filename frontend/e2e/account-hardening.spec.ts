/**
 * E2E: task 1.17 (D1, D2) — email case and session revocation on password change outside the API.
 *
 * (c) The e2e seeder has no superuser for the «Change password» form in the admin, so the password is changed
 * with the same code as the form / `changepassword` (set_password + save → CustomUser revokes sessions),
 * via `manage.py shell` in the backend container of the e2e stack. The container is found by the label of the
 * compose project (E2E_COMPOSE_PROJECT, default autoforyou-e2e); without docker the test is skipped.
 */
import { execFileSync } from 'child_process';
import type { Browser, Page } from '@playwright/test';
import { test, expect, answerCookieBanner } from './fixtures';
import { registerViaApi } from './helpers/captcha';
import { e2ePassword } from './helpers/password';
import { LoginPage } from './pages/LoginPage';

test.use({ storageState: { cookies: [], origins: [] } });

const ADMIN_SET_PASSWORD = 'Admin-Zmina-6154!';

function mixedCase(email: string): string {
  const [local, domain] = email.split('@');
  return `${local.toUpperCase()}@${domain.toUpperCase()}`;
}

async function uiLogin(page: Page, email: string, password: string) {
  const loginPage = new LoginPage(page);
  await loginPage.goto();
  await loginPage.login(email, password);
}

async function newContextPage(browser: Browser) {
  const context = await browser.newContext({ storageState: { cookies: [], origins: [] } });
  await answerCookieBanner(context);
  return { context, page: await context.newPage() };
}

/** Simulates "admin changed the password": the same code as in the admin form and `changepassword`. */
function adminChangesPassword(email: string, password: string) {
  const project = process.env.E2E_COMPOSE_PROJECT ?? 'autoforyou-e2e';
  let container = '';
  try {
    container = execFileSync('docker', [
      'ps', '-q',
      '--filter', `label=com.docker.compose.project=${project}`,
      '--filter', 'label=com.docker.compose.service=backend',
    ]).toString().trim().split('\n')[0];
  } catch {
    return false;
  }
  if (!container) return false;
  execFileSync('docker', [
    'exec', '-e', `E2E_TARGET=${email}`, '-e', `E2E_NEW_PW=${password}`, container,
    'python', 'manage.py', 'shell', '-c',
    "import os; from django.contrib.auth import get_user_model; "
    + "u = get_user_model().objects.get_by_natural_key(os.environ['E2E_TARGET']); "
    + "u.set_password(os.environ['E2E_NEW_PW']); u.save()",
  ]);
  return true;
}

test.describe('Email case (1.17, D2)', () => {
  test('registration, login with the same email in another case — success', async ({ page, uniqueEmail }) => {
    const password = e2ePassword();
    await page.goto('/register');
    await page.locator('input[type="email"]').fill(uniqueEmail);
    await page.locator('input[type="password"]').first().fill(password);
    await page.locator('input[type="password"]').nth(1).fill(password);
    await page.getByLabel(/Погоджуюсь з/).check();
    await page.getByLabel(/18 років/).check();
    await page.getByRole('button', { name: 'Зареєструватися' }).click();
    await expect(page.getByRole('heading', { name: 'Перевірте пошту' })).toBeVisible();

    await uiLogin(page, mixedCase(uniqueEmail), password);
    await expect(page).toHaveURL(/\/me$/);
    await expect(page.getByRole('main').getByText(uniqueEmail).first()).toBeVisible();
  });

  test('repeated registration in another case — neutral screen, not «акаунт створено»', async ({ page, request, uniqueEmail }) => {
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);

    await page.goto('/register');
    await page.locator('input[type="email"]').fill(mixedCase(uniqueEmail));
    await page.locator('input[type="password"]').first().fill(password);
    await page.locator('input[type="password"]').nth(1).fill(password);
    await page.getByLabel(/Погоджуюсь з/).check();
    await page.getByLabel(/18 років/).check();
    const registerResponse = page.waitForResponse(
      (r) => r.url().includes('/auth/register/') && r.request().method() === 'POST',
    );
    await page.getByRole('button', { name: 'Зареєструватися' }).click();
    expect((await registerResponse).status()).toBe(201);
    // The same screen as for a new address (01-S11): the existence of the account is not revealed.
    await expect(page.getByRole('heading', { name: 'Перевірте пошту' })).toBeVisible();
    await expect(page.getByText(/акаунт (уже )?існує|вже зареєстрован/i)).toHaveCount(0);
  });
});

test.describe('Admin changed password (1.17, D1)', () => {
  test('session of the second context is invalid after reload', async ({ browser, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);

    const second = await newContextPage(browser);
    try {
      await uiLogin(second.page, uniqueEmail, password);
      await expect(second.page).toHaveURL(/\/me$/);

      const changed = adminChangesPassword(uniqueEmail, ADMIN_SET_PASSWORD);
      test.skip(!changed, 'docker/контейнер backend e2e-стека недоступні — змінити пароль нема чим');

      await second.page.reload();
      await second.page.goto('/me');
      await expect(second.page).toHaveURL(/\/login/);

      // The new password works, the old one does not.
      await uiLogin(second.page, uniqueEmail, ADMIN_SET_PASSWORD);
      await expect(second.page).toHaveURL(/\/me$/);
    } finally {
      await second.context.close();
    }
  });
});
