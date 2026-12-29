/**
 * E2E: unified states loading / empty / error, rollback of mutations, ConfirmDialog, server
 * redirect of a guest (task 6.2; 23-P5, 23-P39, 23-P45, 23-P46, 08-S7).
 * API errors are modeled via page.route (500 / abort). The pages of C2C social features are skipped
 * if the section is off (flags from /api/v1/site-settings/, as in c2c-flag.spec.ts).
 */
import type { Page, Route } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

type Flags = { c2c_enabled: boolean; c2c_public_posting_enabled: boolean; payments_enabled: boolean };
let flags: Flags;

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const res = await ctx.get('/api/v1/site-settings/');
  expect(res.status()).toBe(200);
  flags = await res.json();
  await ctx.dispose();
});

const GUEST = { cookies: [], origins: [] };
const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
const fail500 = (route: Route) => json(route, { detail: 'Traceback: secret server text' }, 500);

const UNAVAILABLE = 'Сервіс тимчасово недоступний';
const OFFLINE = "Немає з'єднання з сервером";
const RETRY = 'Спробувати ще раз';

test.describe('23-P45: styled 404', () => {
  test('non-existent page → 404 with a link to the home page', async ({ page }) => {
    const resp = await page.goto('/neisnuyucha-storinka');
    expect(resp?.status()).toBe(404);
    await expect(page.getByRole('main').getByRole('link', { name: /головн/i }).first()).toHaveAttribute('href', '/');
  });
});

test.describe('Loading error ≠ empty state (23-P5, 23-P45)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  const PAGES: { path: string; api: string; empty: string; c2c: boolean }[] = [
    { path: '/me/favorites', api: '**/api/v1/favorites/**', empty: 'Тут будуть збережені оголошення.', c2c: false },
    { path: '/me/calculations', api: '**/api/v1/auth/me/calculations/**', empty: 'Розрахунків поки немає', c2c: false },
    { path: '/me/deals', api: '**/api/v1/deals/**', empty: 'Угод поки немає.', c2c: true },
    { path: '/me/local-listings', api: '**/api/v1/local/my-listings/**', empty: 'Оголошень ще немає', c2c: true },
    { path: '/me/saved-searches', api: '**/api/v1/saved-searches/**', empty: 'Немає збережених пошуків', c2c: true },
    { path: '/me/messages', api: '**/api/v1/messages/conversations/**', empty: 'Немає діалогів.', c2c: true },
  ];

  for (const p of PAGES) {
    test(`${p.path}: 500 → ErrorState, повтор завантажує дані`, async ({ page }) => {
      test.skip(p.c2c && !(flags.c2c_enabled && flags.c2c_public_posting_enabled), 'C2C-соціалка вимкнена');
      let broken = true;
      await page.route(p.api, route => (broken ? fail500(route) : route.fallback()));
      await page.goto(p.path);
      await expect(page.getByText(UNAVAILABLE)).toBeVisible();
      await expect(page.getByText(p.empty)).toHaveCount(0);
      await expect(page.getByText('secret server text')).toHaveCount(0);
      broken = false;
      await page.getByRole('button', { name: RETRY }).click();
      await expect(page.getByText(UNAVAILABLE)).toHaveCount(0);
      await expect(page.getByRole('button', { name: RETRY })).toHaveCount(0);
    });

    test(`${p.path}: обрив мережі → «${OFFLINE}»`, async ({ page }) => {
      test.skip(p.c2c && !(flags.c2c_enabled && flags.c2c_public_posting_enabled), 'C2C-соціалка вимкнена');
      await page.route(p.api, route => route.abort());
      await page.goto(p.path);
      await expect(page.getByText(OFFLINE)).toBeVisible();
      await expect(page.getByText(p.empty)).toHaveCount(0);
    });
  }
});

test.describe('Empty states (23-P46)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  const EMPTY: { path: string; api: string; body: unknown; text: string; c2c: boolean; next?: string }[] = [
    { path: '/me/favorites', api: '**/api/v1/favorites/', body: { count: 0, next: null, previous: null, results: [] }, text: 'Тут будуть збережені оголошення.', c2c: false },
    { path: '/me/messages', api: '**/api/v1/messages/conversations/?page=*', body: { count: 0, next: null, previous: null, results: [] }, text: 'Немає діалогів.', c2c: true, next: 'Відкрити оголошення' },
    { path: '/me/deals', api: '**/api/v1/deals/?page=*', body: { count: 0, next: null, previous: null, results: [] }, text: 'Угод поки немає.', c2c: true, next: 'Відкрити оголошення' },
    { path: '/me/local-listings', api: '**/api/v1/local/my-listings/**', body: { count: 0, results: [] }, text: 'Оголошень ще немає', c2c: true },
    { path: '/me/saved-searches', api: '**/api/v1/saved-searches/', body: { count: 0, next: null, previous: null, results: [] }, text: 'Немає збережених пошуків', c2c: true },
  ];

  for (const e of EMPTY) {
    test(`${e.path}: порожній список → EmptyState`, async ({ page }) => {
      test.skip(e.c2c && !(flags.c2c_enabled && flags.c2c_public_posting_enabled), 'C2C-соціалка вимкнена');
      await page.route(e.api, route => json(route, e.body));
      await page.goto(e.path);
      await expect(page.getByText(e.text)).toBeVisible();
      await expect(page.getByRole('button', { name: RETRY })).toHaveCount(0);
      if (e.next) await expect(page.getByRole('link', { name: e.next })).toHaveAttribute('href', '/ua');
    });
  }
});

test.describe('Rollback of mutations on error (23-P39, 08-Q7)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('notifications: «Прочитати все» → 500: the counter did not reset, there is a message', async ({ page }) => {
    const item = (id: number) => ({
      id, type: 'new_message', title: `[E2E] Сповіщення ${id}`, text: '', link: '', is_read: false,
      created_at: new Date().toISOString(),
    });
    await page.route('**/api/v1/notifications/?page=*', route => json(route, { count: 2, next: null, previous: null, results: [item(1), item(2)] }));
    await page.route('**/api/v1/notifications/mark-read/', fail500);
    await page.goto('/me/notifications');
    await expect(page.getByText('[E2E] Сповіщення 1')).toBeVisible();
    await page.getByRole('button', { name: 'Позначити всі прочитаними' }).click();
    await expect(page.getByRole('alert').filter({ hasText: UNAVAILABLE })).toBeVisible();
    // The «mark all as read» button is in place: unread ones did not disappear.
    await expect(page.getByRole('button', { name: 'Позначити всі прочитаними' })).toBeVisible();
  });

  test('saved searches: DELETE → 500: the record stays, there is a message; cancel does not delete', async ({ page }) => {
    test.skip(!(flags.c2c_enabled && flags.c2c_public_posting_enabled), 'C2C-соціалка вимкнена');
    const search = { id: 9001, kind: 'local', name: '[E2E] Пошук', filters: { make: 'Audi' }, notify: true, last_notified_at: null, created_at: new Date().toISOString() };
    let deletes = 0;
    page.on('dialog', () => { throw new Error('нативний dialog не очікується'); });
    await page.route('**/api/v1/saved-searches/', route => json(route, { count: 1, next: null, previous: null, results: [search] }));
    await page.route('**/api/v1/saved-searches/9001/', route => {
      if (route.request().method() === 'DELETE') { deletes += 1; return fail500(route); }
      return route.fallback();
    });
    await page.goto('/me/saved-searches');
    await page.getByRole('button', { name: 'Видалити' }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await dialog.getByRole('button', { name: 'Скасувати' }).click();
    await expect(dialog).toHaveCount(0);
    expect(deletes).toBe(0);
    await page.getByRole('button', { name: 'Видалити' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Видалити' }).click();
    await expect(page.getByRole('alert').filter({ hasText: UNAVAILABLE })).toBeVisible();
    await expect(page.getByText('[E2E] Пошук')).toBeVisible();
  });
});

test.describe('Partners: ConfirmDialog instead of confirm()', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('«Скасувати» — the record stays, «Видалити» — it disappears, no native dialogs', async ({ page }) => {
    let shops = [{ id: 7001, name: '[E2E] СТО', type: 'service', contacts: '', rating: 5, notes: '' }];
    let nativeDialogs = 0;
    page.on('dialog', d => { nativeDialogs += 1; void d.dismiss(); });
    await page.route('**/api/v1/auth/me/trusted-shops/', route => json(route, { count: shops.length, results: shops }));
    await page.route('**/api/v1/auth/me/trusted-shops/7001/', route => {
      if (route.request().method() === 'DELETE') { shops = []; return route.fulfill({ status: 204 }); }
      return route.fallback();
    });
    await page.goto('/me/trusted-shops');
    await expect(page.getByText('[E2E] СТО')).toBeVisible();

    await page.getByRole('button', { name: 'Видалити' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Скасувати' }).click();
    await expect(page.getByText('[E2E] СТО')).toBeVisible();

    await page.getByRole('button', { name: 'Видалити' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Видалити' }).click();
    await expect(page.getByText('[E2E] СТО')).toHaveCount(0);
    await expect(page.getByText('Контактів поки немає')).toBeVisible();
    expect(nativeDialogs).toBe(0);
  });

  test('creating a partner → 500: the form does not freeze, the message is visible', async ({ page }) => {
    await page.route('**/api/v1/auth/me/trusted-shops/', route => {
      if (route.request().method() === 'POST') return fail500(route);
      return json(route, { count: 0, results: [] });
    });
    await page.goto('/me/trusted-shops');
    await page.getByRole('button', { name: '+ Додати' }).click();
    await page.getByPlaceholder('Назва').fill('[E2E] Новий');
    await page.getByRole('button', { name: 'Зберегти' }).click();
    await expect(page.getByRole('alert').filter({ hasText: UNAVAILABLE })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Зберегти' })).toBeEnabled();
  });
});

test.describe('C2C: regions, editing, rates (10-Q7)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test.beforeEach(() => {
    test.skip(!(flags.c2c_enabled && flags.c2c_public_posting_enabled), 'подача оголошень вимкнена');
  });

  // 8.2: the form loads only /local/config/ (regions are substituted by the locality search)
  test('/local/new: config → 500 → ErrorState instead of an empty form', async ({ page }) => {
    await page.route('**/api/v1/local/config/', fail500);
    await page.goto('/local/new');
    await expect(page.getByText(UNAVAILABLE)).toBeVisible();
    await expect(page.getByRole('button', { name: RETRY })).toBeVisible();
    await expect(page.locator('select')).toHaveCount(0);
  });

  // 4.2: the edit page loads the owner's listing from my-listings/<pk>/.
  test('/local/<foreign id>/edit → 404: «Оголошення не знайдено», the URL did not change', async ({ page }) => {
    await page.route('**/api/v1/local/my-listings/999999/', route => json(route, { detail: 'Not found.' }, 404));
    await page.goto('/local/999999/edit');
    await expect(page.getByText('Оголошення не знайдено')).toBeVisible();
    await expect(page).toHaveURL(/\/local\/999999\/edit$/);
  });

  test('/local/<id>/edit → 403: «не знайдено або ви не власник»', async ({ page }) => {
    await page.route('**/api/v1/local/my-listings/999998/', route => json(route, { detail: 'Forbidden' }, 403));
    await page.goto('/local/999998/edit');
    await expect(page.getByText('Оголошення не знайдено або ви не власник')).toBeVisible();
  });

  test('PromoteModal: an empty list of rates → «Просування тимчасово недоступне»', async ({ page }) => {
    test.skip(!flags.payments_enabled, 'платежі вимкнені: модалка не виводиться');
    await page.route('**/api/v1/local/tariffs/', route => json(route, []));
    await page.goto('/me/local-listings');
    const promote = page.getByRole('button', { name: /Підняти|ТОП/ }).first();
    test.skip((await promote.count()) === 0, 'немає активного оголошення для просування');
    await promote.click();
    await expect(page.getByText('Просування тимчасово недоступне')).toBeVisible();
  });
});

test.describe('PAYMENTS_ENABLED: promotion buttons', () => {
  test.use({ storageState: storageStatePath('buyer') });

  // The flags come from SSR (app/layout.tsx -> C2CProvider), they cannot be substituted in the browser:
  // each test checks the actual state of the stack, the opposite variant is skipped.
  async function openMyListings(page: Page) {
    const listing = {
      id: 8001, make: 'Audi', model: 'A4', year: 2018, price: '10000', currency: 'USD', mileage_km: 100000,
      city_name: 'Київ', region_name: 'Київська', status: 'active', expires_at: null, promoted_until: null,
      rejection_reason: '', created_at: new Date().toISOString(),
    };
    await page.route('**/api/v1/local/my-listings/**', route => json(route, { count: 1, results: [listing] }));
    await page.goto('/me/local-listings');
  }

  test('payments_enabled=false → no «Підняти»/«ТОП» buttons', async ({ page }) => {
    test.skip(!(flags.c2c_enabled && flags.c2c_public_posting_enabled), 'C2C-соціалка вимкнена');
    test.skip(flags.payments_enabled, 'стек з PAYMENTS_ENABLED=true');
    await openMyListings(page);
    await expect(page.getByText('Audi A4 2018')).toBeVisible();
    await expect(page.getByRole('button', { name: /Підняти/ })).toHaveCount(0);
  });

  test('payments_enabled=true → the «Підняти» button is there', async ({ page }) => {
    test.skip(!(flags.c2c_enabled && flags.c2c_public_posting_enabled), 'C2C-соціалка вимкнена');
    test.skip(!flags.payments_enabled, 'стек з PAYMENTS_ENABLED=false');
    await openMyListings(page);
    await expect(page.getByRole('button', { name: /Підняти/ })).toBeVisible();
  });
});

test.describe('R3.1: loading.tsx of public routes', () => {
  test.use({ storageState: GUEST });

  // Link prefetches /calculator in the viewport, so loading.tsx is not shown on navigation: the state is
  // non-deterministic.
  test.fixme('R3.1 → 6.2: from home to /calculator shows role=status, then content (prefetch removes loading)', async ({ page }) => {
    await page.goto('/');
    await page.route(url => url.pathname === '/calculator' && url.searchParams.has('_rsc'), async route => {
      await new Promise(r => setTimeout(r, 1500));
      await route.continue();
    });
    await page.locator('a[href="/calculator"]').first().click();
    await expect(page.getByRole('status').first()).toBeVisible();
    await expect(page).toHaveURL(/\/calculator$/);
  });
});

test.describe('08-S7: server redirect of a guest (proxy.ts)', () => {
  test.use({ storageState: GUEST });

  const PROXY_PATHS = ['/me', '/me/favorites', '/me/local-listings', '/me/messages', '/local/new', '/local/1/edit'];

  for (const path of PROXY_PATHS) {
    test(`${path} без cookie → 307 на /login?next=`, async ({ request }) => {
      const resp = await request.get(path, { maxRedirects: 0 });
      expect(resp.status()).toBe(307);
      expect(resp.headers()['location']).toBe(`/login?next=${encodeURIComponent(path)}`);
    });
  }

  test('the query is kept in next', async ({ request }) => {
    const resp = await request.get('/me/favorites?x=1', { maxRedirects: 0 });
    expect(resp.status()).toBe(307);
    expect(resp.headers()['location']).toBe('/login?next=%2Fme%2Ffavorites%3Fx%3D1');
  });

  for (const path of ['/', '/ua', '/calculator']) {
    test(`публічний ${path} без cookie → 200`, async ({ request }) => {
      const resp = await request.get(path, { maxRedirects: 0 });
      expect(resp.status()).toBe(200);
    });
  }

  test('only has_session=1 without tokens: no redirect, but the API → 401 and the client leads to /login', async ({ page, context, baseURL }) => {
    await context.addCookies([{ name: 'has_session', value: '1', url: baseURL! }]);
    const resp = await page.request.get('/me', { maxRedirects: 0 });
    expect(resp.status()).toBe(200);
    await page.goto('/me/favorites');
    await expect(page).toHaveURL(/\/login\?next=%2Fme%2Ffavorites/);
  });
});

test.describe('08-S7: authorized buyer', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('/me → 200 without redirect', async ({ request }) => {
    const resp = await request.get('/me', { maxRedirects: 0 });
    expect(resp.status()).toBe(200);
  });
});
