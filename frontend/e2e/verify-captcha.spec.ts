/**
 * E2E: email confirmation and captcha (task 1.6, 23-P12 + block «widget reset and script blocking»).
 *
 * The e2e stack has no Turnstile keys: the honeypot applies (form token from /auth/config/). Turnstile
 * scenarios
 * (widget reset, blocked script) go via page.route: substitution of /auth/config/ with provider=turnstile
 * and substitution of the challenges.cloudflare.com script.
 * There is no Mailpit in the e2e stack (EMAIL_BACKEND=console), so the scenarios «letter → link» are
 * test.fixme.
 */
import type { Page, Route } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { registerViaApi, captchaToken } from './helpers/captcha';
import { e2ePassword } from './helpers/password';

test.use({ storageState: { cookies: [], origins: [] } });

const isRegisterPost = (r: { url(): string; method(): string }) =>
  r.url().includes('/auth/register/') && r.method() === 'POST';

const TURNSTILE_CONFIG = {
  captcha: {
    provider: 'turnstile',
    site_key: '1x00000000000000000000AA', // the public Cloudflare test key
    login_after_failures: 3,
    on_login: false,
  },
  email_verification_required: true,
};

// Substitution of the Turnstile script: each render/reset issues a new token tok-N; __expire() simulates
// expiry.
const FAKE_TURNSTILE = `
(function () {
  var n = 0, widgets = {}, count = 0;
  window.turnstile = {
    render: function (el, o) {
      var id = 'w' + (++count); widgets[id] = o;
      setTimeout(function () { o.callback('tok-' + (++n)); }, 50);
      return id;
    },
    reset: function (id) { var o = widgets[id]; setTimeout(function () { o.callback('tok-' + (++n)); }, 50); },
    remove: function () {}
  };
  window.__expire = function () { Object.keys(widgets).forEach(function (k) { widgets[k]['expired-callback'](); }); };
})();
`;

async function mockTurnstileConfig(page: Page) {
  await page.route('**/api/v1/auth/config/', (route: Route) =>
    route.fulfill({ json: TURNSTILE_CONFIG, headers: { 'Cache-Control': 'no-store' } }));
}

async function fillRegisterForm(page: Page, email: string) {
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').first().fill('StrongPass123!');
  await page.locator('input[type="password"]').nth(1).fill('StrongPass123!');
  await page.getByLabel(/Погоджуюсь з/).check();
  await page.getByLabel(/18 років/).check();
}

test.describe('Email confirmation (23-P12)', () => {

  test.fixme('P12-1 success: register → Mailpit letter → link → «Email підтверджено» → listing (e2e needs a mail catcher)', async () => {});

  test.fixme('P12-2 a repeated visit by the same link shows an error → needs Mailpit in the e2e stack (see P12-1)', async () => {});

  test('P12-3 unverified: banner in /me, 403 on dealer application with «Надіслати лист ще раз», letter resent', async ({ page, request, uniqueEmail }) => {
    test.setTimeout(90_000);
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);

    await page.goto('/login');
    await page.locator('input[type="email"]').fill(uniqueEmail);
    await page.locator('input[type="password"]').fill(password);
    await page.getByRole('button', { name: 'Увійти' }).click();
    await expect(page).toHaveURL(/\/me$/);

    const banner = page.getByTestId('verify-email-banner');
    await expect(banner.getByText('Підтвердіть email', { exact: true })).toBeVisible();

    // The step «dealer application → 403 email_not_verified» is removed: /dealers is frozen by a flag (2.8).
    // The contract of 403 email_not_verified is covered by the Django tests of IsEmailVerified.

    // Re-sending the letter from the banner in /me.
    await page.goto('/me');
    const resendResponse = page.waitForResponse(
      (r) => r.url().includes('/auth/verify-email/resend/') && r.request().method() === 'POST',
    );
    await page.getByTestId('verify-email-banner').getByRole('button', { name: 'Надіслати ще раз' }).click();
    expect((await resendResponse).status()).toBe(200);
    await expect(page.getByText('Лист надіслано. Перевірте пошту.')).toBeVisible();
  });

  test('P12-4 /verify-email with a false token shows an error', async ({ page }) => {
    await page.goto('/verify-email?uid=abc&token=wrong-token');
    await expect(page.getByRole('heading', { name: 'Не вдалося підтвердити email' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Email підтверджено' })).toHaveCount(0);
  });

  test('P12-5 /verify-email without parameters shows an error without a request', async ({ page }) => {
    await expectNoRequest(
      page,
      (r) => r.url().includes('/auth/verify-email/'),
      async () => {
        await page.goto('/verify-email');
        await expect(page.getByRole('heading', { name: 'Не вдалося підтвердити email' })).toBeVisible();
      },
    );
  });
});

test.describe('Captcha: bypass and server (23-P12)', () => {

  test('without the 18+ checkbox the server rejects registration (400, confirmed_age_18), shown in the API', async ({ request, uniqueEmail }) => {
    const password = e2ePassword();
    const resp = await request.post('/api/v1/auth/register/', {
      data: {
        email: uniqueEmail, password, password2: password, agreed_to_terms: true,
        confirmed_age_18: false, captcha_token: await captchaToken(request),
      },
    });
    expect(resp.status()).toBe(400);
    expect(Object.keys(await resp.json())).toContain('confirmed_age_18');
  });

  test('a filled honeypot field → 400 captcha_failed', async ({ request, uniqueEmail }) => {
    const password = e2ePassword();
    const resp = await request.post('/api/v1/auth/register/', {
      data: {
        email: uniqueEmail, password, password2: password, agreed_to_terms: true,
        confirmed_age_18: true, website: 'http://spam.example', captcha_token: await captchaToken(request),
      },
    });
    expect(resp.status()).toBe(400);
    expect((await resp.json()).code).toBe('captcha_failed');
  });

  test('without a captcha token the server rejects the registration (400 captcha_failed)', async ({ request, uniqueEmail }) => {
    const password = e2ePassword();
    const resp = await request.post('/api/v1/auth/register/', {
      data: { email: uniqueEmail, password, password2: password, agreed_to_terms: true, confirmed_age_18: true },
    });
    expect(resp.status()).toBe(400);
    expect((await resp.json()).code).toBe('captcha_failed');
  });

  test('form: the button is disabled until there is a captcha token, and no request is sent', async ({ page, uniqueEmail }) => {
    // The Turnstile script is replaced by one that never returns a token.
    await mockTurnstileConfig(page);
    await page.route('**/challenges.cloudflare.com/**', (route) =>
      route.fulfill({
        contentType: 'application/javascript',
        body: 'window.turnstile={render:function(){return "w1"},reset:function(){},remove:function(){}};',
      }));
    await page.goto('/register');
    await fillRegisterForm(page, uniqueEmail);

    const submit = page.getByRole('button', { name: 'Зареєструватися' });
    await expect(submit).toBeDisabled();
    await expectNoRequest(page, isRegisterPost, async () => {
      await submit.click({ force: true });
    });
    await expect(page).toHaveURL(/\/register/);
  });
});

test.describe('Captcha: widget reset and script blocking (Н-33)', () => {
  // The turnstile provider is substituted here only on the client (page.route), and the CSP of the stand is
  // built for
  // CAPTCHA_PROVIDER without turnstile and does not let challenges.cloudflare.com in. We check the widget
  // behavior,
  // so the CSP is turned off; the Turnstile domain in CSP is checked by the nginx template (7.1) and
  // security-headers.
  test.use({ bypassCSP: true });

  test.beforeEach(async ({ page }) => {
    await mockTurnstileConfig(page);
  });

  test('Turnstile script blocked → a message, the button is disabled, no request is sent', async ({ page, uniqueEmail }) => {
    await page.route('**/challenges.cloudflare.com/**', (route) => route.abort());
    await page.goto('/register');
    await fillRegisterForm(page, uniqueEmail);

    await expect(
      page.getByText('Не вдалося завантажити перевірку. Вимкніть блокувальник або спробуйте пізніше'),
    ).toBeVisible();
    const submit = page.getByRole('button', { name: 'Зареєструватися' });
    await expect(submit).toBeDisabled();
    await expectNoRequest(page, isRegisterPost, async () => {
      await submit.click({ force: true });
    });
  });

  test('after each server response (and error) the widget resets, the second submission with a new token', async ({ page, uniqueEmail }) => {
    await page.route('**/challenges.cloudflare.com/**', (route) =>
      route.fulfill({ contentType: 'application/javascript', body: FAKE_TURNSTILE }));
    const sentTokens: string[] = [];
    await page.route('**/api/v1/auth/register/', async (route) => {
      sentTokens.push((route.request().postDataJSON() as { captcha_token?: string }).captcha_token ?? '');
      await route.fulfill({
        status: 400,
        json: { code: 'captcha_failed', captcha_token: ['Перевірку не пройдено.'] },
      });
    });

    await page.goto('/register');
    await fillRegisterForm(page, uniqueEmail);
    const submit = page.getByRole('button', { name: 'Зареєструватися' });

    await expect(submit).toBeEnabled();
    await submit.click();
    await expect(page.getByText('Перевірку не пройдено.')).toBeVisible();
    expect(sentTokens).toEqual(['tok-1']);

    // After the server response the widget is reset: the token is new, the button is active again.
    await expect(submit).toBeEnabled();
    await submit.click();
    await expect.poll(() => sentTokens).toEqual(['tok-1', 'tok-2']);
  });

  test('token expired (expired-callback) → the button is disabled again', async ({ page, uniqueEmail }) => {
    await page.route('**/challenges.cloudflare.com/**', (route) =>
      route.fulfill({ contentType: 'application/javascript', body: FAKE_TURNSTILE }));
    await page.goto('/register');
    await fillRegisterForm(page, uniqueEmail);
    const submit = page.getByRole('button', { name: 'Зареєструватися' });
    await expect(submit).toBeEnabled();

    await page.evaluate(() => (window as unknown as { __expire: () => void }).__expire());
    await expect(submit).toBeDisabled();
  });
});
