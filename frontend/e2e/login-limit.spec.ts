/**
 * E2E: login brute-force protection (task 1.5, 23-P9).
 * E2E stack: LOGIN_MAX_FAILURES=5, LOGIN_LOCKOUT_MINUTES=1 (.env.e2e). Each test has its own
 * email so that lockouts do not overlap. Captcha on login comes with task 1.6.
 */
import type { APIRequestContext } from '@playwright/test';
import { test, expect } from './fixtures';
import { captchaToken, captchaTokens, registerViaApi } from './helpers/captcha';
import { e2ePassword } from './helpers/password';

const GUEST = { cookies: [], origins: [] };
const MAX_FAILURES = 5;

async function register(request: APIRequestContext, email: string) {
  await registerViaApi(request, email, e2ePassword());
}

async function failLogins(request: APIRequestContext, email: string, n: number) {
  // After 3 failures the login requires a captcha (1.6): the honeypot token is one-time, its own for each
  // request.
  const tokens = await captchaTokens(request, n);
  for (let i = 0; i < n; i++) {
    const resp = await request.post('/api/v1/auth/token/', {
      data: { email, password: `${e2ePassword()}-wrong`, captcha_token: tokens[i] },
    });
    expect(resp.status()).toBe(401);
  }
}

test.describe('Login lockout (23-P9)', () => {
  test.use({ storageState: GUEST });

  test('after a lockout the correct password is rejected with «Забагато спроб», then login is restored', async ({ page, request, uniqueEmail, loginPage }) => {
    test.setTimeout(150_000);
    await register(request, uniqueEmail);
    await failLogins(request, uniqueEmail, MAX_FAILURES);
    // The lockout is set on the (MAX_FAILURES+1)-th attempt, and the captcha is checked before it (1.6):
    // we send this attempt with a token so that the account is really locked.
    const lockToken = await captchaToken(request);
    const lockResp = await request.post('/api/v1/auth/token/', {
      data: { email: uniqueEmail, password: `${e2ePassword()}-wrong`, captcha_token: lockToken },
    });
    expect(lockResp.status()).toBe(429);

    await loginPage.goto();
    const resp = await loginPage.login(uniqueEmail);
    expect(resp.status()).toBe(429);
    expect(Number(resp.headers()['retry-after'])).toBeGreaterThan(0);

    await expect(page.getByText(/Забагато спроб/)).toBeVisible();
    await expect(loginPage.wrongCredentials).toBeHidden();
    await expect(page).toHaveURL(/\/login/);

    // The lockout is temporary (LOGIN_LOCKOUT_MINUTES=1): requests during the lockout do not extend it.
    await expect
      .poll(
        async () =>
          (
            await request.post('/api/v1/auth/token/', {
              data: { email: uniqueEmail, password: e2ePassword() },
            })
          ).status(),
        { timeout: 90_000, intervals: [5_000] },
      )
      .toBe(200);
  });

  test('N wrong passwords in the form → «Забагато спроб», not «Невірний email або пароль»', async ({ page, uniqueEmail, loginPage }) => {
    // A non-existent email behaves the same as an existing one (no address enumeration).
    await loginPage.goto();
    for (let i = 0; i < MAX_FAILURES; i++) {
      // Wait for the response explicitly: the error text of the previous attempt is still on the screen, and
      // without this
      // the next attempt would start while the previous one is in flight (after the 3rd the button also waits
      // for the captcha).
      const attempt = await loginPage.login(uniqueEmail, `wrong-${i}`);
      expect(attempt.status()).toBe(401);
      await expect(loginPage.wrongCredentials).toBeVisible();
      await expect(loginPage.submitButton).toBeVisible();
    }
    // The Django lockout itself (retry_after in JSON), not a 429 from nginx limit_req.
    const resp = await loginPage.login(uniqueEmail, 'wrong-last');
    expect(resp.status()).toBe(429);
    expect((await resp.json()).retry_after).toBeGreaterThan(0);
    await expect(page.getByText(/Забагато спроб/)).toBeVisible();
  });
});
