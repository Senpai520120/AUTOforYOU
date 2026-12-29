/**
 * E2E: NBU and mail adapters (3.4a), LiqPay and Telegram (3.4b).
 * The integration status page in the Django Admin: /admin/integrations/status/.
 */
import { test, expect, storageStatePath } from './fixtures';
import { fillCalcForm } from './helpers/calc-form';
import { e2ePassword } from './helpers/password';

const STATUS_URL = '/admin/integrations/status/';
const BUTTON_URLS = [
  '/admin/integrations/status/refresh-nbu/',
  '/admin/integrations/status/test-email/',
  '/admin/integrations/status/check-liqpay/',
  '/admin/integrations/status/check-bot/',
];
const NOT_CONFIGURED = 'Відправка листів тимчасово не налаштована, зверніться до підтримки';

test.describe('Admin: NBU and mail check buttons (3.4a)', () => {
  // Requires an admin superuser with the integrations.view_integrationhealth permission, which e2e_seed does
  // not create
  // (staff@e2e.test — only is_staff without permissions). Remove the fixme after adding such a user to
  // e2e_seed.
  test.fixme('3.4a → e2e_seed, no superuser (as in 3.1): «Надіслати тестовий лист» — success, letter in Mailpit or Outbox', async ({ page }) => {
    await page.goto('/admin/login/?next=/admin/');
    await page.getByLabel(/email|користувач|username/i).fill('admin@e2e.test');
    await page.getByLabel(/пароль|password/i).fill(process.env.E2E_PASSWORD ?? '');
    await page.getByRole('button', { name: /увійти|log in/i }).click();
    await page.goto(STATUS_URL);
    await page.getByRole('button', { name: 'Надіслати тестовий лист' }).click();
    await expect(page.locator('.messagelist .success')).toBeVisible();
  });

  test.describe('regular user', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('bypass: the status page leads to the admin login, no table', async ({ page }) => {
      await page.goto(STATUS_URL);
      await expect(page).toHaveURL(/\/admin\/login\//);
      await expect(page.locator('#integrations-status-table')).toHaveCount(0);
    });

    for (const url of BUTTON_URLS) {
      test(`обхід: POST ${url} веде на вхід в адмінку, а не виконує дію`, async ({ page }) => {
        // The CSRF token is taken by the admin login page: without it Django would answer 403 before the redirect.
        await page.goto('/admin/login/');
        const csrf = (await page.context().cookies()).find((c) => c.name === 'csrftoken')?.value ?? '';
        expect(csrf, 'сторінка входу в адмінку не віддала csrftoken').not.toBe('');
        const resp = await page.request.post(url, { headers: { 'X-CSRFToken': csrf }, maxRedirects: 0 });
        expect(resp.status()).toBe(302);
        expect(resp.headers()['location']).toMatch(/\/admin\/login\//);
      });
    }
  });
});

test.describe('Password reset, mail not configured (3.4a)', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('503 from the API — the text «Відправка листів тимчасово не налаштована» is shown on the form, no "sent"', async ({ page }) => {
    await page.route('**/api/v1/auth/password-reset/', (route) =>
      route.fulfill({ status: 503, json: { detail: NOT_CONFIGURED, configured: false } }),
    );
    await page.goto('/password-reset');
    await page.getByLabel('Email').fill('nobody@e2e.test');
    const submit = page.getByRole('button', { name: 'Надіслати посилання' });
    await expect(submit).toBeEnabled();
    const answered = page.waitForResponse((r) =>
      r.url().includes('/api/v1/auth/password-reset/') && r.request().method() === 'POST');
    await submit.click();
    expect((await answered).status()).toBe(503);
    await expect(page.getByTestId('form-error')).toHaveText(NOT_CONFIGURED);
    await expect(page.getByTestId('reset-sent')).toHaveCount(0);
  });
});

test.describe('Calculator: demo rate (3.4a, 02-C8)', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('the rate from the seed has source demo, and the demo banner is shown', async ({ page }) => {
    // Mechanism 2.6 shows only DemoBanner by is_demo in the UI; there is no separate field of the rate source in
    // the UI,
    // so the source is checked in the API response, and the banner — on the page.
    await page.goto('/calculator');
    const answered = page.waitForResponse((r) =>
      r.url().includes('/api/v1/pricing/calculate/') && r.request().method() === 'POST');
    await fillCalcForm(page);
    await page.getByRole('button', { name: 'Розрахувати' }).click();
    const resp = await answered;
    expect(resp.status()).toBe(201);
    const body = await resp.json();
    expect(body.exchange_rate_source).toBe('demo');
    expect(body.is_demo).toBe(true);
    await expect(page.getByTestId('calc-result')).toBeVisible();
    await expect(page.getByTestId('demo-banner').first()).toBeVisible();
  });
});

test.describe('Promotion: LiqPay payment (3.4b)', () => {
  test.use({ storageState: storageStatePath('seller') });

  async function openPromoteModal(page: import('@playwright/test').Page) {
    await page.goto('/me/local-listings');
    const active = page.getByRole('link', { name: 'Skoda Octavia 2018' });
    const card = page.locator('div.rounded-xl').filter({ has: active });
    await card.getByRole('button', { name: /Підняти/ }).click();
    const pay = page.getByRole('button', { name: /^Оплатити/ });
    await expect(pay).toBeEnabled();
    return pay;
  }

  test('bypass: 503 «Оплата тимчасово недоступна» — text in the modal, no transition to liqpay', async ({ page }) => {
    const liqpayRequests: string[] = [];
    page.on('request', (r) => { if (/liqpay\.(ua|com)/.test(r.url())) liqpayRequests.push(r.url()); });
    await page.route('**/api/v1/local/listings/*/promote/', (route) =>
      route.fulfill({ status: 503, json: { detail: 'Оплата тимчасово недоступна', configured: false } }),
    );
    const pay = await openPromoteModal(page);
    await pay.click();
    // 4.1: known promote 503 texts are shown in the modal; other 5xx texts stay generic (6.2).
    await expect(page.getByRole('alert').filter({ hasText: 'Оплата тимчасово недоступна' })).toBeVisible();
    await expect(page).toHaveURL(/\/me\/local-listings/);
    expect(liqpayRequests).toEqual([]);
  });

  test('success: checkout from the API leads to the LiqPay page (request intercepted)', async ({ page }) => {
    await page.route('**/api/v1/local/listings/*/promote/', (route) =>
      route.fulfill({
        status: 201,
        json: {
          payment_id: 1, order_id: 'promo-e2e', sandbox: true,
          checkout_url: 'https://www.liqpay.ua/api/3/checkout?data=e2e&signature=e2e',
          form_data: { data: 'e2e', signature: 'e2e' },
        },
      }),
    );
    await page.route(/liqpay\.(ua|com)/, (route) =>
      route.fulfill({ status: 200, contentType: 'text/html', body: '<html><body>liqpay stub</body></html>' }),
    );
    const pay = await openPromoteModal(page);
    await pay.click();
    await page.waitForURL(/liqpay\.ua/);
    await expect(page.getByText('liqpay stub')).toBeVisible();
  });
});

test.describe('Registration: mail not configured (3.4a, A8)', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  async function fillAndSubmit(page: import('@playwright/test').Page, emailSent: boolean) {
    const password = e2ePassword();
    await page.route('**/api/v1/auth/register/', (route) =>
      route.fulfill({
        status: 201,
        json: { email: 'nobody@e2e.test', first_name: '', last_name: '', phone: '', email_sent: emailSent },
      }),
    );
    await page.goto('/register');
    await page.locator('input[type="email"]').fill('nobody@e2e.test');
    await page.locator('input[type="password"]').first().fill(password);
    await page.locator('input[type="password"]').nth(1).fill(password);
    await page.getByLabel(/Погоджуюсь з/).check();
    await page.getByLabel(/18 років/).check();
    await page.getByRole('button', { name: 'Зареєструватися' }).click();
  }

  test('email_sent=false: text about mail not configured, without «ми надіслали»', async ({ page }) => {
    await fillAndSubmit(page, false);
    await expect(page.getByTestId('register-email-unavailable')).toContainText('Відправка листів тимчасово не налаштована');
    await expect(page.getByText('ми надіслали')).toHaveCount(0);
  });

  test('email_sent=true: «ми надіслали на неї лист»', async ({ page }) => {
    await fillAndSubmit(page, true);
    await expect(page.getByTestId('register-email-sent')).toContainText('ми надіслали');
    await expect(page.getByTestId('register-email-unavailable')).toHaveCount(0);
  });
});
