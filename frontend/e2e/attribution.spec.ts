/**
 * E2E: first-touch visit source at registration (task 2.14, Н-37).
 * UTMs live in sessionStorage (no cookie) and are sent in the body of the registration POST; in their own
 * "My data" export the user sees their own source.
 */
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import { e2ePassword } from './helpers/password';
import { LoginPage } from './pages/LoginPage';

test.use({ storageState: { cookies: [], origins: [] } });

async function fillRegister(page: Page, email: string, password: string) {
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').first().fill(password);
  await page.locator('input[type="password"]').nth(1).fill(password);
  await page.getByLabel(/Погоджуюсь з/).check();
  await page.getByLabel(/18 років/).check();
}

async function submitRegister(page: Page) {
  const req = page.waitForRequest((r) => r.url().includes('/auth/register/') && r.method() === 'POST');
  await page.getByRole('button', { name: 'Зареєструватися' }).click();
  const request = await req;
  await expect(page.getByRole('heading', { name: 'Перевірте пошту' })).toBeVisible();
  return JSON.parse(request.postData() ?? '{}') as { attribution?: { utm?: Record<string, string> } };
}

async function myExport(page: Page, email: string, password: string) {
  const loginPage = new LoginPage(page);
  await loginPage.goto();
  await loginPage.login(email, password);
  await expect(page).toHaveURL(/\/me$/);
  const resp = await page.request.get('/api/v1/auth/me/export/');
  expect(resp.status()).toBe(200);
  return (await resp.json()) as { profile: { first_touch_utm: Record<string, string> } };
}

test('success: UTM from the calculator reaches registration, is kept in sessionStorage, not in a cookie', async ({ page, uniqueEmail }) => {
  const password = e2ePassword();
  await page.goto('/calculator?utm_source=tiktok&utm_campaign=test');
  // UTM is written after hydration: wait, do not read it right after goto.
  await expect.poll(() => page.evaluate(() => window.sessionStorage.getItem('afy:attribution') ?? '')).toContain('tiktok');
  await page.goto('/register');
  await fillRegister(page, uniqueEmail, password);
  const body = await submitRegister(page);
  expect(body.attribution?.utm?.source).toBe('tiktok');
  const cookies = await page.context().cookies();
  expect(cookies.some((c) => c.value.includes('tiktok'))).toBe(false);
  const data = await myExport(page, uniqueEmail, password);
  expect(data.profile.first_touch_utm.source).toBe('tiktok');
});

test('bypass: garbage and a long string in sessionStorage — registration passes, source is empty', async ({ page, uniqueEmail }) => {
  const password = e2ePassword();
  await page.goto('/register');
  await page.evaluate(() => window.sessionStorage.setItem('afy:attribution', JSON.stringify({
    utm: { source: 'x'.repeat(5000), evil: '<script>' }, referrer: 'javascript:alert(1)', entry_page_url: '//evil.test',
  })));
  await fillRegister(page, uniqueEmail, password);
  await submitRegister(page);
  const data = await myExport(page, uniqueEmail, password);
  expect(data.profile.first_touch_utm).toEqual({});
});

test('no UTM: attribution is not sent, registration works', async ({ page, uniqueEmail }) => {
  const password = e2ePassword();
  await page.goto('/register');
  // AttributionCapture writes the record after hydration (layout is dynamic, 6.7): first wait for the record,
  // otherwise the deletion may happen earlier and capture writes entry_page_url again.
  await expect
    .poll(() => page.evaluate(() => window.sessionStorage.getItem('afy:attribution')))
    .not.toBeNull();
  await page.evaluate(() => window.sessionStorage.removeItem('afy:attribution'));
  await fillRegister(page, uniqueEmail, password);
  const body = await submitRegister(page);
  expect(body.attribution).toBeUndefined();
});
