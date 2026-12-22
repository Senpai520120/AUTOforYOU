/**
 * E2E: защита входа от перебора (задача 1.5, 23-P9).
 * Стек e2e: LOGIN_MAX_FAILURES=5, LOGIN_LOCKOUT_MINUTES=1 (.env.e2e). Каждый тест — свой
 * email, чтобы блокировки не пересекались. Капча на входе — после задачи 1.6.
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
  // После 3 неудач вход требует капчу (1.6): токен honeypot одноразовый — свой на каждый запрос.
  const tokens = await captchaTokens(request, n);
  for (let i = 0; i < n; i++) {
    const resp = await request.post('/api/v1/auth/token/', {
      data: { email, password: `${e2ePassword()}-wrong`, captcha_token: tokens[i] },
    });
    expect(resp.status()).toBe(401);
  }
}

test.describe('Блокування входу (23-P9)', () => {
  test.use({ storageState: GUEST });

  test('після блокування вірний пароль відхиляється з «Забагато спроб», потім вхід відновлюється', async ({ page, request, uniqueEmail, loginPage }) => {
    test.setTimeout(150_000);
    await register(request, uniqueEmail);
    await failLogins(request, uniqueEmail, MAX_FAILURES);
    // Блокировка ставится на (MAX_FAILURES+1)-й попытке, а капча проверяется раньше неё (1.6):
    // эту попытку шлём с токеном, чтобы аккаунт реально оказался заблокирован.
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

    // Блокування тимчасове (LOGIN_LOCKOUT_MINUTES=1): запити під час блокування не продовжують її.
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

  test('N невірних паролів у формі → «Забагато спроб», а не «Невірний email або пароль»', async ({ page, uniqueEmail, loginPage }) => {
    // Неіснуючий email поводиться так само, як існуючий (немає перебору адрес).
    await loginPage.goto();
    for (let i = 0; i < MAX_FAILURES; i++) {
      // Відповідь чекаємо явно: текст помилки попередньої спроби ще на екрані, і без цього
      // наступна спроба стартувала б, поки летить попередня (після 3-ї кнопка ще й чекає капчу).
      const attempt = await loginPage.login(uniqueEmail, `wrong-${i}`);
      expect(attempt.status()).toBe(401);
      await expect(loginPage.wrongCredentials).toBeVisible();
      await expect(loginPage.submitButton).toBeVisible();
    }
    // Саме блокування Django (retry_after в JSON), а не 429 від nginx limit_req.
    const resp = await loginPage.login(uniqueEmail, 'wrong-last');
    expect(resp.status()).toBe(429);
    expect((await resp.json()).retry_after).toBeGreaterThan(0);
    await expect(page.getByText(/Забагато спроб/)).toBeVisible();
  });
});
