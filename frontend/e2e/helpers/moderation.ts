import { chromium, expect, test, type Browser } from '@playwright/test';

/** Модератор moderator@e2e.test (e2e_seed) схвалює оголошення дією в адмінці, як на бойовому сайті. */
export async function approveInAdmin(browser: Browser, listingId: number) {
  // The admin session cookie is Secure and the e2e stack is plain http: Chromium makes an exception for localhost,
  // WebKit drops the cookie. The browser under test is the seller's, so the moderator may use another one.
  const own = browser.browserType().name() === 'webkit' ? await chromium.launch() : null;
  const ctx = await (own ?? browser).newContext({
    baseURL: test.info().project.use.baseURL, storageState: { cookies: [], origins: [] },
  });
  const page = await ctx.newPage();
  await page.goto('/admin/login/?next=/admin/');
  await page.getByLabel(/email|користувач|username/i).fill('moderator@e2e.test');
  await page.getByLabel(/пароль|password/i).fill(process.env.E2E_PASSWORD ?? '');
  await page.getByRole('button', { name: /увійти|log in/i }).click();
  await expect(page).toHaveURL(/\/admin\/$/);
  await page.goto(`/admin/local_listings/locallisting/?id__exact=${listingId}`);
  const rows = page.locator('input[name="_selected_action"]');
  await expect(rows).toHaveCount(1);
  await expect(rows).toHaveValue(String(listingId));
  await rows.check();
  await page.locator('select[name="action"]').selectOption('approve_listings');
  await page.locator('button[name="index"]').click();
  await expect(page.getByText('Опубліковано оголошень: 1.')).toBeVisible();
  await ctx.close();
  await own?.close();
}
