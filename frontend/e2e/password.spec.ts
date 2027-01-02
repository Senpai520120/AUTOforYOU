/**
 * E2E: password reset and change, logout on all devices (task 1.7, 23-P10, 23-P11).
 *
 * Letters are intercepted by the Mailpit of the e2e stack (HTTP API at MAILPIT_URL, by default
 * http://localhost:8025).
 * The e2e stack has no Turnstile keys, so the honeypot applies (form token from /auth/config/).
 */
import type { APIRequestContext, Browser, Page, Route } from '@playwright/test';
import { test, expect, answerCookieBanner } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { captchaToken, registerViaApi } from './helpers/captcha';
import { e2ePassword } from './helpers/password';

test.use({ storageState: { cookies: [], origins: [] } });

const MAILPIT = process.env.MAILPIT_URL ?? 'http://localhost:8025';
const NEW_PASSWORD = 'Nova-Parol-8472!';
const THIRD_PASSWORD = 'Tretij-Parol-5193!';

async function mailCount(request: APIRequestContext, to: string): Promise<number> {
  const resp = await request.get(`${MAILPIT}/api/v1/search`, { params: { query: `to:"${to}" subject:"скидання пароля"` } });
  expect(resp.status()).toBe(200);
  return ((await resp.json()) as { messages_count: number }).messages_count;
}

/** Waits for the letter for the address and returns the parameters of the password reset link. */
async function resetLink(request: APIRequestContext, to: string): Promise<string> {
  let id = '';
  await expect.poll(async () => {
    const resp = await request.get(`${MAILPIT}/api/v1/search`, { params: { query: `to:"${to}" subject:"скидання пароля"` } });
    const body = (await resp.json()) as { messages: { ID: string }[] };
    id = body.messages[0]?.ID ?? '';
    return id;
  }, { message: 'лист скидання пароля не надійшов у Mailpit', timeout: 20_000 }).not.toBe('');
  const message = (await (await request.get(`${MAILPIT}/api/v1/message/${id}`)).json()) as { Text: string };
  const match = message.Text.match(/(https?:\/\/\S+\/password-reset\/confirm\?uid=\S+&token=\S+)/);
  expect(match, 'у листі немає посилання скидання').not.toBeNull();
  return new URL(match![1]).pathname + new URL(match![1]).search;
}

async function uiLogin(page: Page, email: string, password: string) {
  await page.goto('/login');
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(password);
  await page.getByRole('button', { name: 'Увійти' }).click();
}

async function newContextPage(browser: Browser) {
  const context = await browser.newContext({ storageState: { cookies: [], origins: [] } });
  await answerCookieBanner(context);
  return { context, page: await context.newPage() };
}

async function fillNewPassword(page: Page, password: string) {
  await page.getByLabel('Новий пароль', { exact: true }).fill(password);
  await page.getByLabel('Повторіть пароль').fill(password);
  await page.getByRole('button', { name: 'Змінити пароль' }).click();
}

test.describe('Password reset (23-P10)', () => {
  test('success: «Забули пароль?» → email → letter → link → new password → login', async ({ page, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);

    await page.goto('/login');
    await page.getByRole('link', { name: 'Забули пароль?' }).click();
    await expect(page).toHaveURL(/\/password-reset$/);
    await page.getByLabel('Email').fill(uniqueEmail);
    const submit = page.getByRole('button', { name: 'Надіслати посилання' });
    await expect(submit).toBeEnabled(); // the honeypot token matures in ~3 s
    await submit.click();
    await expect(page.getByTestId('reset-sent')).toContainText('Якщо акаунт із такою адресою існує');

    const link = await resetLink(request, uniqueEmail);
    await page.goto(link);
    await fillNewPassword(page, NEW_PASSWORD);
    await expect(page.getByTestId('reset-done')).toBeVisible();

    // The old password no longer works, the new one does.
    await uiLogin(page, uniqueEmail, password);
    await expect(page.getByText('Невірний email або пароль')).toBeVisible();
    await page.locator('input[type="password"]').fill(NEW_PASSWORD);
    await page.getByRole('button', { name: 'Увійти' }).click();
    await expect(page).toHaveURL(/\/me$/);
  });

  test('the response is the same for a foreign email; there is no letter', async ({ page, request, uniqueEmail }) => {
    await page.goto('/password-reset');
    await page.getByLabel('Email').fill(uniqueEmail); // there is no account with this address
    const submit = page.getByRole('button', { name: 'Надіслати посилання' });
    await expect(submit).toBeEnabled();
    await submit.click();
    await expect(page.getByTestId('reset-sent')).toContainText('Якщо акаунт із такою адресою існує');
    // There is no letter for a non-existent account (the positive control with a letter is in the captcha bypass
    // test).
    expect(await mailCount(request, uniqueEmail)).toBe(0);
  });

  test('error/bypass: reopening the same link and a corrupted token show a clear text, the password does not change', async ({ page, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    await page.goto('/password-reset');
    await page.getByLabel('Email').fill(uniqueEmail);
    const submit = page.getByRole('button', { name: 'Надіслати посилання' });
    await expect(submit).toBeEnabled();
    await submit.click();
    await expect(page.getByTestId('reset-sent')).toBeVisible();
    const link = await resetLink(request, uniqueEmail);

    // A corrupted token.
    await page.goto(`${link}x`);
    await fillNewPassword(page, THIRD_PASSWORD);
    await expect(page.getByTestId('form-error')).toContainText('Посилання недійсне або термін його дії минув.');

    // A weak password with a valid token: validator error text, the token stays valid.
    await page.goto(link);
    // The token is removed from the address after loading; the Referrer-Policy header is set.
    await expect(page).toHaveURL(/\/password-reset\/confirm$/);
    expect(page.url()).not.toContain('token');
    await fillNewPassword(page, '12345678');
    await expect(page.getByTestId('form-error')).toBeVisible();
    await expect(page.getByTestId('reset-done')).toHaveCount(0);

    // A successful change, then reopening the same link.
    await page.goto(link);
    await fillNewPassword(page, NEW_PASSWORD);
    await expect(page.getByTestId('reset-done')).toBeVisible();
    await page.goto(link);
    await fillNewPassword(page, THIRD_PASSWORD);
    await expect(page.getByTestId('form-error')).toContainText('Посилання недійсне або термін його дії минув.');

    // The password is still NEW_PASSWORD, not THIRD_PASSWORD.
    await uiLogin(page, uniqueEmail, THIRD_PASSWORD);
    await expect(page.getByText('Невірний email або пароль')).toBeVisible();
    await page.locator('input[type="password"]').fill(NEW_PASSWORD);
    await page.getByRole('button', { name: 'Увійти' }).click();
    await expect(page).toHaveURL(/\/me$/);
  });

  test('Referrer-Policy: no-referrer on the reset pages', async ({ request }) => {
    for (const path of ['/password-reset', '/password-reset/confirm']) {
      const resp = await request.get(path);
      expect(resp.headers()['referrer-policy'], path).toBe('no-referrer');
    }
  });

  test('the confirm page without parameters: a message, no request', async ({ page }) => {
    await expectNoRequest(
      page,
      (r) => r.url().includes('/password-reset/confirm/'),
      async () => {
        await page.goto('/password-reset/confirm');
        await expect(page.getByText('Посилання недійсне або термін його дії минув.')).toBeVisible();
      },
    );
  });

  test('captcha: the widget is visible; without a token the button is disabled and no request is sent', async ({ page, uniqueEmail }) => {
    await page.route('**/api/v1/auth/config/', (route: Route) =>
      route.fulfill({
        json: {
          captcha: { provider: 'turnstile', site_key: '1x00000000000000000000AA', login_after_failures: 3, on_login: false },
          email_verification_required: true,
        },
        headers: { 'Cache-Control': 'no-store' },
      }));
    // The Turnstile script that never returns a token.
    await page.route('**/challenges.cloudflare.com/**', (route) =>
      route.fulfill({
        contentType: 'application/javascript',
        body: 'window.turnstile={render:function(){return "w1"},reset:function(){},remove:function(){}};',
      }));
    await page.goto('/password-reset');
    await page.getByLabel('Email').fill(uniqueEmail);
    await expect(page.getByTestId('captcha-widget')).toBeAttached();
    const submit = page.getByRole('button', { name: 'Надіслати посилання' });
    await expect(submit).toBeDisabled();
    await expectNoRequest(
      page,
      (r) => r.url().includes('/auth/password-reset/') && r.method() === 'POST',
      async () => { await submit.click({ force: true }); },
    );
  });

  test('captcha bypass: a direct POST without a token → 400 captcha_failed, no letter', async ({ request, uniqueEmail }) => {
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    const denied = await request.post('/api/v1/auth/password-reset/', { data: { email: uniqueEmail } });
    expect(denied.status()).toBe(400);
    expect((await denied.json()).code).toBe('captcha_failed');

    const ok = await request.post('/api/v1/auth/password-reset/', {
      data: { email: uniqueEmail, captcha_token: await captchaToken(request) },
    });
    expect(ok.status()).toBe(200);
    await resetLink(request, uniqueEmail);
    expect(await mailCount(request, uniqueEmail)).toBe(1); // one letter - from the second request
  });

  test.fixme('P10-turnstile: Turnstile test key passes the widget, letter arrives → needs challenges.cloudflare.com access', async () => {});
});

test.describe('Password change and sessions (23-P11)', () => {
  test('success: change in /me/security, the other device is logged out, login with the new password', async ({ page, browser, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);

    // The second device logs in first: its session must be revoked by the password change.
    const second = await newContextPage(browser);
    try {
      await uiLogin(second.page, uniqueEmail, password);
      await expect(second.page).toHaveURL(/\/me$/);

      await uiLogin(page, uniqueEmail, password);
      await expect(page).toHaveURL(/\/me$/);
      await page.getByRole('main').getByRole('link', { name: /Безпека/ }).click();
      await expect(page).toHaveURL(/\/me\/security$/);

      await page.getByLabel('Поточний пароль').fill(password);
      await page.getByLabel('Новий пароль', { exact: true }).fill(NEW_PASSWORD);
      await page.getByLabel('Повторіть новий пароль').fill(NEW_PASSWORD);
      await page.getByRole('button', { name: 'Змінити пароль' }).click();
      await expect(page.getByRole('status')).toContainText('Пароль змінено, інші пристрої вийшли з акаунту');

      // The current device stays in the system (new cookie pair).
      await page.goto('/me');
      await expect(page).toHaveURL(/\/me$/);
      await expect(page.getByRole('main').getByText(uniqueEmail).first()).toBeVisible();

      // The second device is thrown out to /login.
      await second.page.goto('/me');
      await expect(second.page).toHaveURL(/\/login/);
    } finally {
      await second.context.close();
    }

    // Login with the new password.
    await page.context().clearCookies();
    await uiLogin(page, uniqueEmail, NEW_PASSWORD);
    await expect(page).toHaveURL(/\/me$/);
  });

  test('error: wrong current password - error text, the password does not change', async ({ page, request, uniqueEmail }) => {
    test.setTimeout(90_000);
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);
    await expect(page).toHaveURL(/\/me$/);
    await page.goto('/me/security');
    await page.getByLabel('Поточний пароль').fill('Zovsim-Inshij-1234!');
    await page.getByLabel('Новий пароль', { exact: true }).fill(NEW_PASSWORD);
    await page.getByLabel('Повторіть новий пароль').fill(NEW_PASSWORD);
    await page.getByRole('button', { name: 'Змінити пароль' }).click();
    await expect(page.getByRole('alert').filter({ hasText: 'Поточний пароль невірний.' })).toBeVisible();
    await expect(page.getByLabel('Поточний пароль')).toBeFocused();
    await expect(page.getByText('Пароль змінено, інші пристрої вийшли з акаунту')).toHaveCount(0);

    await page.context().clearCookies();
    await uiLogin(page, uniqueEmail, password); // the old password is still valid
    await expect(page).toHaveURL(/\/me$/);
  });

  test('«Вийти на всіх пристроях»: the current and the other device go to /login', async ({ page, browser, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    const second = await newContextPage(browser);
    try {
      await uiLogin(second.page, uniqueEmail, password);
      await expect(second.page).toHaveURL(/\/me$/);

      await uiLogin(page, uniqueEmail, password);
      await expect(page).toHaveURL(/\/me$/);
      await page.goto('/me/security');
      await page.getByRole('button', { name: 'Вийти на всіх пристроях' }).click();
      await expect(page).toHaveURL(/\/login$/);

      await page.goto('/me');
      await expect(page).toHaveURL(/\/login/);
      await second.page.goto('/me');
      await expect(second.page).toHaveURL(/\/login/);
    } finally {
      await second.context.close();
    }
  });

  test('a guest on /me/security is redirected to /login', async ({ page }) => {
    await page.goto('/me/security');
    await expect(page).toHaveURL(/\/login\?next=%2Fme%2Fsecurity/);
  });
});
