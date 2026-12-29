/**
 * E2E: subscriptions for import lots (11.10).
 * The default e2e stack runs with LOTS_ENABLED=false: there the catalogue flow is skipped, the API refusal is
 * checked for real and the cabinet page is checked with a mocked list.
 */
import type { APIRequestContext, Route } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

const API = '/api/v1/saved-searches/';
const json = (route: Route, body: unknown) =>
  route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });

let lotsEnabled = false;

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const response = await ctx.get('/api/v1/site-settings/');
  expect(response.status()).toBe(200);
  lotsEnabled = (await response.json()).lots_enabled;
  await ctx.dispose();
});

async function clearE2ESubscriptions(api: APIRequestContext) {
  const body = await (await api.get(API)).json();
  for (const s of body.results) {
    if (String(s.name).startsWith('[E2E]')) await api.delete(`${API}${s.id}/`);
  }
}

test.describe('Lot subscriptions: buyer', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('success: catalog filter → «Зберегти пошук» → subscription in the account → deletion', async ({ page, api }) => {
    test.skip(!lotsEnabled, 'стек без LOTS_ENABLED');
    await clearE2ESubscriptions(await api('buyer'));
    const name = '[E2E] Лоти BMW';

    await page.goto('/listings?search=BMW&max_price=20000');
    await page.getByRole('button', { name: 'Зберегти пошук' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Назва').fill(name);
    const saved = page.waitForResponse((r) => r.url().endsWith(API) && r.request().method() === 'POST');
    await dialog.getByRole('button', { name: 'Зберегти', exact: true }).click();
    const response = await saved;
    expect(response.status()).toBe(201);
    expect(await response.json()).toMatchObject({
      kind: 'lot', filters: { search: 'BMW', max_price: '20000.00', currency: 'USD' },
    });

    await page.goto('/me/saved-searches');
    const row = page.getByRole('listitem').filter({ hasText: name });
    await expect(row.getByText('Лоти з аукціонів')).toBeVisible();
    await expect(row.getByText(/–20\s000 \$/)).toBeVisible();
    await row.getByRole('button', { name: 'Видалити' }).click();
    await page.getByRole('button', { name: 'Видалити пошук' }).click();
    await expect(row).toHaveCount(0);
  });

  test('bypass: while lots are disabled, the API does not accept a subscription', async ({ api }) => {
    test.skip(lotsEnabled, 'стек з LOTS_ENABLED');
    const buyer = await api('buyer');
    const response = await buyer.post(API, { data: { name: '[E2E] Лоти', kind: 'lot', filters: { make: 'BMW' } } });
    expect(response.status()).toBe(404);
  });

  test('account: a lot subscription leads to the lot catalog, notifications are turned off', async ({ page }) => {
    const subscription = {
      id: 1, kind: 'lot', name: '[E2E] Лоти BMW', notify: true, last_notified_at: null,
      created_at: '2026-12-01T10:00:00Z', filters: { make: 'BMW', max_price: '20000', currency: 'USD' },
    };
    let patched: unknown = null;
    await page.route('**/api/v1/saved-searches/**', (route) => {
      if (route.request().method() !== 'PATCH') {
        return json(route, { count: 1, next: null, previous: null, results: [subscription] });
      }
      patched = route.request().postDataJSON();
      return json(route, { ...subscription, notify: false });
    });

    await page.goto('/me/saved-searches');

    const row = page.getByRole('listitem').filter({ hasText: subscription.name });
    await expect(row.getByText('Лоти з аукціонів')).toBeVisible();
    await expect(row.getByText(/BMW, –20\s000 \$/)).toBeVisible();
    await expect(row.getByRole('link', { name: 'Відкрити пошук →' }))
      .toHaveAttribute('href', '/listings?make=BMW&max_price=20000&currency=USD');
    await row.getByLabel('Повідомляти').selectOption({ label: 'Не повідомляти' });
    await expect(row.getByLabel('Повідомляти')).toHaveValue('off');
    expect(patched).toEqual({ notify: false });
  });
});

test.describe('Lot subscriptions: guest', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('bypass: «Зберегти пошук» leads to login and sends nothing', async ({ page }) => {
    test.skip(!lotsEnabled, 'стек без LOTS_ENABLED');
    await page.goto('/listings?search=BMW');
    await expectNoRequest(page, (r) => r.url().includes(API), async () => {
      await page.getByRole('button', { name: 'Зберегти пошук' }).click();
      await expect(page).toHaveURL(/\/login/);
    });
  });
});
