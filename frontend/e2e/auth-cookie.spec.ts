/**
 * E2E: frontend on cookie authentication (task 1.4): 23-P8, 23-P3, 23-P4, 09-Q7/08-Q2, 08-S7, 11-S5.
 *
 * Each scenario that logs out or refreshes the session logs in by itself (not via storageState):
 * refresh is rotated and revoked, shared role state would break the other tests.
 */
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { fillCalcForm } from './helpers/calc-form';
import { e2ePassword } from './helpers/password';

const GUEST = { cookies: [], origins: [] };
const REFRESH_PATH = '/api/v1/auth/token/refresh/';

async function apiLogin(page: Page, email = 'seller@e2e.test') {
  const resp = await page.request.post('/api/v1/auth/token/', { data: { email, password: e2ePassword() } });
  expect(resp.status()).toBe(200);
}

async function cookie(page: Page, name: string) {
  return (await page.context().cookies()).find((c) => c.name === name);
}

test.use({ storageState: GUEST });

test.describe('23-P8: login via form', () => {
  test('session only in an httpOnly cookie, SSR works after login', async ({ page, loginPage, header }) => {
    await loginPage.goto();
    await loginPage.login('seller@e2e.test');
    await expect(page).toHaveURL(/\/me$/);
    await expect(header.accountButton).toBeVisible();

    const keys = await page.evaluate(() => Object.keys(localStorage));
    expect(keys).not.toContain('access');
    expect(keys).not.toContain('refresh');
    const access = await cookie(page, 'access');
    expect(access?.httpOnly).toBe(true);
    expect(access?.sameSite).toBe('Lax');
    expect((await cookie(page, 'refresh'))?.httpOnly).toBe(true);

    // Authorized SSR (serverGetAuthed): the Next server sees the session from the access cookie.
    const html = await (await page.request.get('/me')).text();
    expect(html).toContain('data-ssr-auth="user"');

    // The public SSR page renders after login as before.
    const calculator = await page.goto('/calculator');
    expect(calculator?.status()).toBe(200);
    await expect(header.accountButton).toBeVisible();
  });

  test('bypass: one user\'s SSR does not reach a guest (no cache)', async ({ page, playwright, baseURL }) => {
    await apiLogin(page);
    expect(await (await page.request.get('/me')).text()).toContain('data-ssr-auth="user"');

    const guest = await playwright.request.newContext({ baseURL, storageState: GUEST });
    try {
      // Without has_session the guest is cut off by proxy.ts (307), SSR of the page does not run at all.
      const redirected = await guest.get('/me', { maxRedirects: 0 });
      expect(redirected.status()).toBe(307);
      // With only the session marker (no tokens) SSR serves the guest version, not someone else's cache.
      const html = await (await guest.get('/me', { headers: { Cookie: 'has_session=1' } })).text();
      expect(html).toContain('data-ssr-auth="guest"');
      expect(html).not.toContain('seller@e2e.test');
    } finally {
      await guest.dispose();
    }
  });

  test('old tokens from localStorage (before 1.4) are removed on load', async ({ page }) => {
    await page.addInitScript(() => {
      if (!sessionStorage.getItem('seeded')) {
        localStorage.setItem('access', 'legacy-access');
        localStorage.setItem('refresh', 'legacy-refresh');
        sessionStorage.setItem('seeded', '1');
      }
    });
    await page.goto('/');
    await expect.poll(() => page.evaluate(() => localStorage.getItem('refresh'))).toBeNull();
    expect(await page.evaluate(() => localStorage.getItem('access'))).toBeNull();
  });

  test('guest without session marker does not send profile and refresh', async ({ page, header }) => {
    await expectNoRequest(
      page,
      (r) => /\/auth\/(profile|token\/refresh)\//.test(r.url()),
      async () => {
        await page.goto('/calculator');
        await expect(header.loginLink).toBeVisible();
      },
    );
  });

  test('bypass: POST with cookie but without X-CSRFToken → 403', async ({ page }) => {
    await apiLogin(page);
    const resp = await page.request.post('/api/v1/auth/me/trusted-shops/', {
      data: { name: '[E2E] csrf-bypass' },
    });
    expect(resp.status()).toBe(403);
    expect(await resp.text()).toContain('CSRF');
  });
});

test.describe('23-P3: logout revokes refresh', () => {
  test('after «Вийти» /me → /login?next=%2Fme, old refresh → 401', async ({ page, playwright, baseURL, header }) => {
    await apiLogin(page);
    await page.goto('/me');
    await expect(header.accountButton).toBeVisible();
    const oldRefresh = await cookie(page, 'refresh');
    expect(oldRefresh).toBeTruthy();

    const logout = page.waitForResponse((r) => r.url().includes('/auth/token/logout/'));
    await header.logout();
    expect((await logout).status()).toBe(200);
    await expect(page).toHaveURL(/\/$/);
    await expect(header.loginLink).toBeVisible();
    expect(await cookie(page, 'access')).toBeUndefined();
    expect(await cookie(page, 'refresh')).toBeUndefined();

    await page.goto('/me');
    await expect(page).toHaveURL(/\/login\?next=%2Fme$/);

    // A separate context with only the old cookie: the body is empty, refresh with the cookie, CSRF is present.
    const ctx = await playwright.request.newContext({ baseURL, storageState: { cookies: [oldRefresh!], origins: [] } });
    try {
      await ctx.get('/api/v1/auth/csrf/');
      const csrf = (await ctx.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
      const resp = await ctx.post(REFRESH_PATH, { headers: { 'X-CSRFToken': csrf } });
      expect(resp.status()).toBe(401);
    } finally {
      await ctx.dispose();
    }
  });
});

test.describe('08-S2: failed logout does not pretend to be a logout', () => {
  test('bypass: network down on logout → message, the session does not "disappear" only on the client', async ({ page, header }) => {
    await apiLogin(page);
    await page.goto('/me');
    await expect(header.accountButton).toBeVisible();
    await page.route('**/api/v1/auth/token/logout/', (route) => route.abort());

    // alert() blocks the page until the dialog is closed: accept it inside the event handler itself
    // (not after an await in the test), so as not to depend on a race between click() and accept() in a slow
    // CI.
    const messages: string[] = [];
    page.on('dialog', (d) => { messages.push(d.message()); void d.accept().catch(() => {}); });
    await header.logout({ noWaitAfter: true });
    await expect.poll(() => messages.length, { timeout: 15_000 }).toBeGreaterThan(0);
    expect(messages[0]).toContain('Не вдалося вийти');

    await expect(page).toHaveURL(/\/me$/);
    await expect(header.accountButton).toBeVisible();
    expect(await cookie(page, 'refresh')).toBeTruthy();
  });
});

test.describe('23-P4: expired access and parallel requests', () => {
  test('several 401s at once → exactly one refresh, user stays in the session', async ({ page, header }) => {
    const counters = (status: number) => Promise.all(
      ['/messages/unread-count/', '/notifications/unread-count/'].map((path) =>
        page.waitForResponse((r) => r.url().includes(path) && r.status() === status)),
    );
    await page.clock.install();
    await apiLogin(page);
    // First load of the counters (200): wait, so as not to confuse it with the repeat after refresh.
    const initial = counters(200);
    await page.goto('/me');
    await expect(header.accountButton).toBeVisible();
    await initial;

    // The browser removes the access cookie after Max-Age — the server sees the same as after 15 minutes.
    await page.context().clearCookies({ name: 'access' });
    const refreshes: string[] = [];
    page.on('request', (r) => { if (r.url().includes(REFRESH_PATH)) refreshes.push(r.url()); });

    const rejected = counters(401);
    const refreshed = page.waitForResponse((r) => r.url().includes(REFRESH_PATH));
    const retried = counters(200);
    // The header polls two counters in parallel every 30 s.
    await page.clock.fastForward(30_000);
    await rejected;
    expect((await refreshed).status()).toBe(200);
    await retried;

    expect(refreshes).toHaveLength(1);
    expect(await cookie(page, 'access')).toBeTruthy();
    await expect(header.accountButton).toBeVisible();
    await expect(page).toHaveURL(/\/me$/);
  });

  test('bypass: refresh is also gone → clear redirect to /login', async ({ page, header }) => {
    await page.clock.install();
    await apiLogin(page);
    await page.goto('/me');
    await expect(header.accountButton).toBeVisible();

    await page.context().clearCookies({ name: 'access' });
    await page.context().clearCookies({ name: 'refresh' });
    await page.clock.fastForward(30_000);

    await expect(page).toHaveURL(/\/login\?next=%2Fme$/);
    await expect(page.getByRole('heading', { name: 'Вхід' })).toBeVisible();
  });
});

test.describe('09-Q7 / 08-Q2: expired cookie does not get in the way of a guest', () => {
  test('guest with a garbage access cookie counts on the calculator without redirect', async ({ page, baseURL }) => {
    await page.context().addCookies([{ name: 'access', value: 'garbage.token.value', url: baseURL! }]);
    await page.goto('/calculator');

    await page.getByLabel('Ціна аукціону ($)', { exact: true }).fill('5000');
    await page.getByLabel("Об'єм двигуна, л", { exact: true }).selectOption('2000');
    await page.getByLabel('Рік випуску', { exact: true }).fill('2018');
    await fillCalcForm(page);
    await page.getByRole('button', { name: 'Розрахувати' }).click();

    await expect(page.getByRole('heading', { name: 'Деталізація вартості «під ключ»' })).toBeVisible();
    await expect(page).toHaveURL(/\/calculator\?/);
  });
});

test.describe('08-S7: return via ?next=', () => {
  test('guest on /me/favorites → login → back to /me/favorites', async ({ page, loginPage }) => {
    await page.goto('/me/favorites');
    await expect(page).toHaveURL(/\/login\?next=%2Fme%2Ffavorites$/);
    await page.waitForLoadState('networkidle'); // the form must be hydrated before the click
    await loginPage.login('buyer@e2e.test');
    await expect(page).toHaveURL(/\/me\/favorites$/);
  });

  for (const evil of [
    'https://evil.example',
    '//evil.example',
    '/\\evil.example',
    '/\t/evil.example',
    '/\n/evil.example',
    'javascript:alert(1)',
  ]) {
    // Name without control characters (tab, newline) — otherwise it cannot be found with --grep.
    const label = JSON.stringify(evil);
    test(`обхід: next=${label} ігнорується`, async ({ page, baseURL, loginPage }) => {
      await page.goto(`/login?next=${encodeURIComponent(evil)}`);
      await page.waitForLoadState('networkidle'); // the form must be hydrated before the click
      await loginPage.login('buyer@e2e.test');
      await expect(page).toHaveURL(/\/me$/);
      expect(new URL(page.url()).origin).toBe(new URL(baseURL!).origin);
    });
  }
});

test.describe('11-S5: /cookies page', () => {
  test('describes httpOnly cookies, not tokens in localStorage', async ({ page }) => {
    await page.goto('/cookies');
    const main = page.locator('main');
    await expect(main).toContainText('HttpOnly');
    await expect(main.getByRole('row', { name: /access/ })).toContainText('cookie, HttpOnly');
    await expect(main.getByRole('row', { name: /^refresh/ })).toContainText('cookie, HttpOnly');
    await expect(main.getByRole('row', { name: /csrftoken/ }).first()).toBeVisible();
    await expect(main.getByRole('row', { name: /access/ })).not.toContainText('localStorage');
  });
});
