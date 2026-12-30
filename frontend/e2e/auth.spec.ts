/**
 * E2E: login and logout (23-P1, 23-P3).
 * The password is taken only from E2E_PASSWORD (the same one used when e2e_seed was run).
 */
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import { e2ePassword } from './helpers/password';

const GUEST = { cookies: [], origins: [] };

test.describe('Login (23-P1)', () => {
  test.use({ storageState: GUEST });

  test('correct password → /me, «Вийти» and the email in the header', async ({ page, loginPage, header }) => {
    await loginPage.goto();
    await loginPage.login('seller@e2e.test');

    await expect(page).toHaveURL(/\/me$/);
    await expect(header.accountButton).toBeVisible();
    await expect(page.getByText('seller@e2e.test').first()).toBeVisible();
    // Session is only the httpOnly cookie (task 1.4).
    expect(await page.evaluate(() => localStorage.getItem('access'))).toBeNull();
    expect(await cookieNames(page)).toContain('access');
  });

  test('wrong password → message, we stay on /login, no token', async ({ page, loginPage }) => {
    await loginPage.goto();
    const response = await loginPage.login('seller@e2e.test', `${e2ePassword()}-wrong`);
    expect(response.status()).toBe(401);

    await expect(loginPage.wrongCredentials).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
    expect(await cookieNames(page)).not.toContain('access');
    expect(await cookieNames(page)).not.toContain('refresh');
  });
});

test.describe('The sign-in form without any script', () => {
  test.use({ storageState: GUEST, javaScriptEnabled: false });

  // A form that appears only in the browser draws late and moves the page under the thumb.
  test('is already in the HTML of the server, with the reason for the sign-in', async ({ page, loginPage }) => {
    await loginPage.goto('/local/new');

    await expect(loginPage.email).toBeVisible();
    await expect(loginPage.submitButton).toBeVisible();
    await expect(page.getByTestId('listing-submit-notice')).toBeVisible();
  });
});

test.describe('Login before the page\'s JavaScript has loaded', () => {
  test.use({ storageState: GUEST });

  // Only the bundles are held back, so React never hydrates: the form is the one the server rendered.
  test.beforeEach(async ({ page }) => {
    await page.route('**/_next/static/**', (route) =>
      route.request().resourceType() === 'script' ? route.abort() : route.continue(),
    );
  });

  // The browser then sends the form itself: with GET the e-mail and password would be in the URL,
  // the history and the server logs.
  test('submitting the form does not put the e-mail or password into the URL', async ({ page, loginPage }) => {
    await loginPage.goto();
    await loginPage.email.fill('seller@e2e.test');
    await loginPage.password.fill(e2ePassword());

    const sent = page.waitForRequest((r) => r.isNavigationRequest());
    await loginPage.submitButton.click();
    const request = await sent;

    expect(request.method()).toBe('POST');
    expect(new URL(request.url()).search).toBe('');
  });
});

test.describe('Logout (23-P3)', () => {
  // Own login, not the storageState of seller: logout revokes refresh on the server,
  // and the shared state of other tests would break.
  test.use({ storageState: GUEST });

  test.beforeEach(async ({ page }) => {
    const login = await page.request.post('/api/v1/auth/token/', {
      data: { email: 'seller@e2e.test', password: e2ePassword() },
    });
    expect(login.status()).toBe(200);
  });

  test('after «Вийти» /me leads to /login, session cookie deleted', async ({ page, header }) => {
    await page.goto('/me');
    await expect(page.getByText('seller@e2e.test').first()).toBeVisible();

    await header.logout();
    await expect(header.loginLink).toBeVisible();

    expect(await cookieNames(page)).not.toContain('access');
    expect(await cookieNames(page)).not.toContain('refresh');

    await page.goto('/me');
    await expect(page).toHaveURL(/\/login/);
  });
  // Refresh revocation after logout (08-S2) — e2e/auth-cookie.spec.ts, 23-P3.
});

async function cookieNames(page: Page): Promise<string[]> {
  return (await page.context().cookies()).map((c) => c.name);
}
