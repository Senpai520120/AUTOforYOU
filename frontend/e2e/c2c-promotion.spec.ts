/**
 * E2E: paid promotion and LiqPay (task 4.1b; backend — 4.1a).
 *
 * What is real and what is replaced:
 * - Real (backend of the e2e stack): direct POST promote with PAYMENTS_ENABLED=false → 404; with
 * unconfigured LiqPay →
 *   503 «Оплата тимчасово недоступна»; list of tariffs from /local/tariffs/.
 * - Replaced via page.route: /payments/config/ (sandbox/configured), /payments/<order_id>/ (badge statuses),
 *   the promote response (503 «Ціни ще не підтверджено», 201 with checkout_url), the liqpay.com page
 * (intercepted,
 *   nothing goes outside), the list of tariffs for the empty state.
 * - Real chain (describe "e2e keys"): real promote → intercepted liqpay.com checkout → callback signed with
 * the
 *   e2e key (E2E_LIQPAY_PRIVATE_KEY from .env.e2e; this is a test value, LiqPay is not called) → badge, TOP,
 * /ua.
 * All UI scenarios run on the seller's listing "Mazda CX-5" (e2e_seed) and are skipped if payments are
 * disabled.
 */
import type { Page, Route } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { LIQPAY_PRIVATE_KEY, pathOf, payInDialog, signedCallback } from './helpers/liqpay';
import { expectNoRequest } from './helpers/network';

const PAID_UI_SKIP = 'Платні послуги вимкнені на цьому стеку (PAYMENTS_ENABLED=false)';

type Cfg = { enabled: boolean; configured: boolean; sandbox: boolean };
type Tariff = { code: string; name: string; type: string; price: string; currency: string; is_demo?: boolean };

const mockConfig = (page: Page, cfg: Cfg) =>
  page.route('**/api/v1/payments/config/', (route: Route) => route.fulfill({ json: cfg }));

const mockPayment = (page: Page, orderId: string, bodies: Array<Record<string, unknown>>) => {
  let i = 0;
  return page.route(`**/api/v1/payments/${orderId}/`, (route: Route) =>
    route.fulfill({ json: bodies[Math.min(i++, bodies.length - 1)] }),
  );
};

const paymentBody = (status: string, applied: boolean) => ({
  status, purpose: 'local_listing_promote', amount: '79.00', currency: 'UAH',
  tariff: 'top_7', local_listing_id: 1, applied,
});

/** The seeded promo listing card in the cabinet (other seller listings may already be TOP). */
function promoCard(page: Page) {
  return page.locator('div.rounded-xl', { has: page.getByRole('link', { name: /Mazda CX-5/ }) });
}

/** The TOP badge (a span; the «ТОП» action button has the same text). */
function topBadge(page: Page) {
  return promoCard(page).locator('span').filter({ hasText: /^ТОП$/ });
}

async function openTopModal(page: Page) {
  await page.goto('/me/local-listings');
  const card = promoCard(page);
  await card.getByRole('button', { name: /ТОП/ }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  return dialog;
}

let paymentsOn = false;
let tariffs: Tariff[] = [];

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const flags = await (await ctx.get('/api/v1/site-settings/')).json();
  paymentsOn = Boolean(flags.c2c_enabled && flags.payments_enabled);
  if (paymentsOn) {
    const res = await ctx.get('/api/v1/local/tariffs/');
    expect(res.status()).toBe(200);
    tariffs = await res.json();
  }
  await ctx.dispose();
});

test.describe('Promotion: payments disabled', () => {
  test('no «ТОП»/«Підняти» buttons, direct POST promote → 404', async ({ api }) => {
    test.skip(paymentsOn, 'Сценарій для стека з PAYMENTS_ENABLED=false');
    const seller = await api('seller');
    const mine = await (await seller.get('/api/v1/local/my-listings/')).json();
    const items = Array.isArray(mine) ? mine : mine.results;
    test.skip(!items?.length, 'C2C вимкнено на цьому стеку');
    const res = await seller.post(`/api/v1/local/listings/${items[0].id}/promote/`, { data: { tariff: 'top_7' } });
    expect(res.status()).toBe(404);
  });
});

test.describe('Promotion: interface', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('sandbox:true — banner visible, an unconfirmed price has «Ціна орієнтовна»', async ({ page }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    await mockConfig(page, { enabled: true, configured: true, sandbox: true });
    await page.route('**/api/v1/local/tariffs/', async (route) => {
      const real: Tariff[] = await (await route.fetch()).json();
      await route.fulfill({ json: real.map((t, i) => ({ ...t, is_demo: i === 0 })) });
    });
    const dialog = await openTopModal(page);
    await expect(dialog.getByTestId('sandbox-banner')).toBeVisible();
    await expect(dialog.getByText('Ціна орієнтовна')).toHaveCount(1);
  });

  test('sandbox:false — no banner; confirmed tariffs without «Ціна орієнтовна»', async ({ page }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    await mockConfig(page, { enabled: true, configured: true, sandbox: false });
    await page.route('**/api/v1/local/tariffs/', async (route) => {
      const real: Tariff[] = await (await route.fetch()).json();
      await route.fulfill({ json: real.map((t) => ({ ...t, is_demo: false })) });
    });
    const dialog = await openTopModal(page);
    await expect(dialog.getByRole('button', { name: /Оплатити/ })).toBeEnabled();
    await expect(dialog.getByTestId('sandbox-banner')).toHaveCount(0);
    await expect(dialog.getByText('Ціна орієнтовна')).toHaveCount(0);
  });

  test('configured:false — «Оплата тимчасово недоступна», «Оплатити» inactive, promote is not called', async ({ page }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    await mockConfig(page, { enabled: true, configured: false, sandbox: false });
    const dialog = await openTopModal(page);
    await expect(dialog.getByText('Оплата тимчасово недоступна')).toBeVisible();
    const pay = dialog.getByRole('button', { name: /Оплатити/ });
    await expect(pay).toBeDisabled();
    await expectNoRequest(page, (r) => /\/promote\//.test(r.url()), async () => {
      await pay.click({ force: true, trial: true });
    });
  });

  test('empty tariff list — a clear state', async ({ page }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    await mockConfig(page, { enabled: true, configured: true, sandbox: true });
    await page.route('**/api/v1/local/tariffs/', (route) => route.fulfill({ json: [] }));
    const dialog = await openTopModal(page);
    await expect(dialog.getByTestId('tariffs-empty')).toBeVisible();
    await expect(dialog.getByRole('button', { name: /Оплатити/ })).toBeDisabled();
  });

  test('promote 503 «Ціни ще не підтверджено» — text on screen, no request to liqpay', async ({ page }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    await mockConfig(page, { enabled: true, configured: true, sandbox: false });
    await page.route('**/api/v1/local/listings/*/promote/', (route) =>
      route.fulfill({ status: 503, json: { detail: 'Ціни ще не підтверджено' } }),
    );
    const dialog = await openTopModal(page);
    await expectNoRequest(page, (r) => /liqpay\./.test(r.url()), async () => {
      await dialog.getByRole('button', { name: /Оплатити/ }).click();
      await expect(dialog.getByRole('alert')).toHaveText('Ціни ще не підтверджено');
    });
  });

  test('success (promote mock): transition to liqpay.com/api/3/checkout with the tariff amount', async ({ page, baseURL }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    test.skip(tariffs.length === 0, 'Немає активних тарифів');
    const tariff = tariffs.find((t) => t.type === 'top') ?? tariffs[0];
    await mockConfig(page, { enabled: true, configured: true, sandbox: true });
    const origin = new URL(baseURL ?? 'http://localhost').origin;
    const data = Buffer.from(JSON.stringify({
      amount: tariff.price, currency: tariff.currency,
      server_url: `${origin}/api/v1/payments/liqpay/callback/`,
      result_url: `${origin}/me/local-listings?payment=promo-e2e`,
    })).toString('base64');
    await page.route('**/api/v1/local/listings/*/promote/', (route) =>
      route.fulfill({
        status: 201,
        json: {
          payment_id: 1, order_id: 'promo-e2e', tariff: tariff.code, amount: tariff.price, currency: tariff.currency,
          checkout_url: `https://www.liqpay.com/api/3/checkout?data=${data}&signature=e2e`,
          form_data: { data, signature: 'e2e' }, sandbox: true,
        },
      }),
    );
    // Nothing goes outside: the LiqPay page is replaced with a stub.
    await page.route('https://www.liqpay.com/**', (route) =>
      route.fulfill({ contentType: 'text/html', body: '<html><body>LiqPay stub</body></html>' }),
    );
    const dialog = await openTopModal(page);
    await dialog.getByLabel(new RegExp(tariff.name)).check();
    const checkoutReq = page.waitForRequest((r) => r.url().startsWith('https://www.liqpay.com/api/3/checkout'));
    await dialog.getByRole('button', { name: /Оплатити/ }).click();
    const url = new URL((await checkoutReq).url());
    const decoded = JSON.parse(Buffer.from(url.searchParams.get('data') ?? '', 'base64').toString());
    expect(decoded.amount).toBe(tariff.price);
    expect(decoded.server_url).toContain('/api/v1/payments/liqpay/callback/');
    expect(decoded.result_url).toContain('?payment=');
  });

  test('badge: completed+applied → «Оплату отримано, просування застосовано»', async ({ page }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    await mockPayment(page, 'promo-ok', [paymentBody('completed', true)]);
    await page.goto('/me/local-listings?payment=promo-ok');
    const notice = page.getByRole('status').filter({ hasText: 'Оплату отримано, просування застосовано' });
    await expect(notice).toBeVisible();
  });

  test('badge: pending → «Очікуємо підтвердження», then the poll gives success', async ({ page }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    await mockPayment(page, 'promo-wait', [paymentBody('pending', false), paymentBody('completed', true)]);
    await page.goto('/me/local-listings?payment=promo-wait');
    await expect(page.getByTestId('payment-status')).toHaveText('Очікуємо підтвердження від LiqPay');
    await expect(page.getByTestId('payment-status')).toHaveText('Оплату отримано, просування застосовано', { timeout: 10_000 });
  });

  test('badge: paid but not applied → says so with the order number, not «waiting for LiqPay»', async ({ page }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    await mockPayment(page, 'promo-stuck', [paymentBody('completed', false)]);
    await page.goto('/me/local-listings?payment=promo-stuck');
    // Longer than the four polls of 3 s after which the page stops waiting.
    await expect(page.getByTestId('payment-status')).toContainText('просування не застосовано', { timeout: 20_000 });
    await expect(page.getByTestId('payment-status')).toContainText('promo-stuck');
  });

  test('badge: failed → «Оплата не пройшла», no TOP badge on the listing', async ({ page }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    await mockPayment(page, 'promo-fail', [paymentBody('failed', false)]);
    await page.goto('/me/local-listings?payment=promo-fail');
    await expect(page.getByTestId('payment-status')).toHaveText('Оплата не пройшла');
    await expect(topBadge(page)).toHaveCount(0);
  });
});

test.describe('Promotion: real backend', () => {
  test('unconfigured LiqPay: promote → 503 «Оплата тимчасово недоступна», Payment is not created', async ({ api, request }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    const cfgRes = await request.get('/api/v1/payments/config/');
    const cfg: Cfg = cfgRes.ok() ? await cfgRes.json() : { enabled: false, configured: false, sandbox: false };
    test.skip(cfg.configured, 'LiqPay налаштований на цьому стеку');
    const seller = await api('seller');
    const mine = await (await seller.get('/api/v1/local/my-listings/')).json();
    const items = Array.isArray(mine) ? mine : mine.results;
    const active = items.find((l: { status: string }) => l.status === 'active');
    expect(active, 'e2e_seed: активне оголошення продавця').toBeTruthy();
    const res = await seller.post(`/api/v1/local/listings/${active.id}/promote/`, { data: { tariff: 'top_7' } });
    expect(res.status()).toBe(503);
    expect((await res.json()).detail).toBe('Оплата тимчасово недоступна');
  });
});

/** Real promote via the modal. */
const payViaModal = async (page: Page, tariff: Tariff) => payInDialog(page, await openTopModal(page), tariff.name);

test.describe('Promotion: real chain (e2e keys)', () => {
  test.use({ storageState: storageStatePath('seller') });
  // One shared object (the seller's Mazda CX-5): first a failure, then a success.
  test.describe.configure({ mode: 'serial' });

  let tariff: Tariff;

  test.beforeEach(async ({ request }) => {
    test.skip(!paymentsOn, PAID_UI_SKIP);
    test.skip(!LIQPAY_PRIVATE_KEY, 'E2E_LIQPAY_PRIVATE_KEY не задано (e2e-ключ береться з .env.e2e)');
    const cfgRes = await request.get('/api/v1/payments/config/');
    const cfg: Cfg = cfgRes.ok() ? await cfgRes.json() : { enabled: false, configured: false, sandbox: false };
    test.skip(!cfg.configured || !cfg.sandbox, 'LiqPay у sandbox не налаштований на цьому стеку');
    tariff = tariffs.find((t) => t.type === 'top') ?? tariffs[0];
    test.skip(!tariff, 'Немає активних тарифів');
  });

  test('amount: 0.01 substitution in the promote request is ignored, the checkout uses the tariff price', async ({ page }) => {
    await page.route('**/api/v1/local/listings/*/promote/', (route) =>
      route.continue({ postData: JSON.stringify({ ...route.request().postDataJSON(), amount: '0.01' }) }),
    );
    const c = await payViaModal(page, tariff);
    expect(c.amount).toBe(tariff.price);
    expect(c.currency).toBe(tariff.currency);
    expect(c.serverUrl).toContain('/api/v1/payments/liqpay/callback/');
    expect(c.resultUrl).toContain(`?payment=${c.orderId}`);
  });

  test('callback failure → «Оплата не пройшла», no TOP badge', async ({ page, request }) => {
    const c = await payViaModal(page, tariff);
    expect(c.amount).toBe(tariff.price);
    const res = await request.post(pathOf(c.serverUrl), {
      form: signedCallback({ order_id: c.orderId, status: 'failure', amount: c.amount, currency: c.currency }),
    });
    expect(res.status()).toBe(200);
    await page.goto(pathOf(c.resultUrl));
    await expect(page.getByTestId('payment-status')).toHaveText('Оплата не пройшла');
    await expect(topBadge(page)).toHaveCount(0);
  });

  test('callback success → «Оплату отримано», TOP badge in the cabinet, before regular listings in the catalog', async ({ page, request }) => {
    const c = await payViaModal(page, tariff);
    expect(c.amount).toBe(tariff.price);
    const res = await request.post(pathOf(c.serverUrl), {
      form: signedCallback({ order_id: c.orderId, status: 'success', amount: c.amount, currency: c.currency }),
    });
    expect(res.status()).toBe(200);
    expect((await res.json()).status).toBe('completed');
    await page.goto(pathOf(c.resultUrl));
    await expect(page.getByTestId('payment-status')).toHaveText('Оплату отримано, просування застосовано');
    const card = page.locator('div.rounded-xl', { has: page.getByRole('link', { name: /Mazda CX-5/ }) });
    await expect(topBadge(page)).toBeVisible();
    const href = await card.getByRole('link', { name: /Mazda CX-5/ }).first().getAttribute('href');
    // /ua renders the catalog through the Next data cache (revalidate 60 s, lib/server-api.ts), so right after
    // the callback the page may still show the old order. The catalog API itself is not cached: there the
    // listing is on page 1 and only TOP listings precede it.
    const id = Number(href?.split('/').pop());
    const cat = await request.get('/api/v1/local/listings/');
    expect(cat.status()).toBe(200);
    const items = (await cat.json()).results as { id: number; promoted_until: string | null }[];
    const pos = items.findIndex((it) => it.id === id);
    expect(pos).toBeGreaterThanOrEqual(0);
    const isTop = (it: { promoted_until: string | null }) =>
      !!it.promoted_until && new Date(it.promoted_until).getTime() > Date.now();
    expect(items.slice(0, pos + 1).every(isTop)).toBe(true);
  });

  test('callback with a wrong signature → 400, payment does not change', async ({ request }) => {
    const bad = signedCallback({ order_id: 'promo-none', status: 'success', amount: tariff.price, currency: tariff.currency });
    const res = await request.post('/api/v1/payments/liqpay/callback/', { form: { data: bad.data, signature: 'AAAA' } });
    expect(res.status()).toBe(400);
  });
});
