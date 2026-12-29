/**
 * E2E: closed pages (23-P2).
 * Protection: server redirect of proxy.ts by the has_session cookie (6.2) + client-side useRequireAuth (1.4).
 * The full set of proxy routes - e2e/states.spec.ts (PROXY_PATHS); here - without the frozen /b2b,
 * /dealers/apply.
 */
import { test, expect, storageStatePath } from './fixtures';

const PRIVATE_PATHS = [
  '/me',
  '/me/favorites',
  '/me/local-listings',
  '/me/messages',
  // '/b2b', '/dealers/apply' - modules frozen (2.8): the pages respond 404, not a redirect to /login.
  '/local/new',
];

test.describe('Guest on closed pages', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  for (const path of PRIVATE_PATHS) {
    test(`${path} → /login`, async ({ page }) => {
      await page.goto(path);
      await expect(page).toHaveURL(/\/login/);
      await expect(page.getByRole('heading', { name: 'Вхід' })).toBeVisible();
    });
  }

  test('08-S7: after login returns to the page with ?next=', async ({ page, loginPage }) => {
    await page.goto('/me/favorites');
    await expect(page).toHaveURL(/\/login\?next=%2Fme%2Ffavorites/);
    await page.waitForLoadState('networkidle'); // the form must be hydrated before the click
    await loginPage.login('buyer@e2e.test');
    await expect(page).toHaveURL(/\/me\/favorites$/);
  });

  test('10-S7: an external next is ignored', async ({ page, baseURL, loginPage }) => {
    await page.goto('/login?next=https://evil.example/');
    await page.waitForLoadState('networkidle');
    await loginPage.login('buyer@e2e.test');
    await expect(page).toHaveURL(/\/me$/);
    expect(new URL(page.url()).origin).toBe(new URL(baseURL!).origin);
  });

  test('08-S7: server redirect without JS (proxy.ts by the has_session cookie)', async ({ request }) => {
    const resp = await request.get('/me', { maxRedirects: 0 });
    expect(resp.status()).toBe(307);
    expect(resp.headers()['location']).toBe('/login?next=%2Fme');
  });
});

test.describe('buyer on closed pages', () => {
  test.use({ storageState: storageStatePath('buyer') });

  for (const path of PRIVATE_PATHS) {
    test(`${path} відкривається без редіректу`, async ({ page, header }) => {
      await page.goto(path);
      // The redirect to /login happens in useEffect after the profile loads, so first
      // wait for the authorized state of the header, otherwise the URL check is falsely green.
      await expect(header.accountButton).toBeVisible();
      await expect(page).toHaveURL(new RegExp(`${path}$`));
    });
  }
});
