import { chromium, expect, test, type Browser, type Page } from '@playwright/test';

/** A page of moderator@e2e.test (e2e_seed) signed in to the Django admin, as on the live site. */
export async function openAdmin(browser: Browser): Promise<{ page: Page; close: () => Promise<void> }> {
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
  const close = async () => {
    await ctx.close();
    await own?.close();
  };
  return { page, close };
}

/** Ticks the only row of the ad's list and starts an admin action on it. */
async function runListingAction(page: Page, listingId: number, action: string) {
  await page.goto(`/admin/local_listings/locallisting/?id__exact=${listingId}`);
  const rows = page.locator('input[name="_selected_action"]');
  await expect(rows).toHaveCount(1);
  await expect(rows).toHaveValue(String(listingId));
  await rows.check();
  await page.locator('select[name="action"]').selectOption(action);
  await page.locator('button[name="index"]').click();
}

const MASTERS = '/admin/services/proprofile/';

/** Starts an admin action on the profile called `name` after opening it: publishing needs a read profile. */
async function runMasterAction(page: Page, name: string, action: string) {
  const row = page.getByRole('row').filter({ hasText: name });
  await page.goto(`${MASTERS}?status__exact=moderation`);
  await row.getByRole('link').click();
  await expect(page).toHaveURL(/\/change\//);
  await page.goto(`${MASTERS}?status__exact=moderation`);
  await row.getByRole('checkbox').check();
  await page.locator('select[name="action"]').selectOption(action);
  await page.locator('button[name="index"]').click();
}

export async function publishMasterInAdmin(browser: Browser, name: string) {
  const { page, close } = await openAdmin(browser);
  await runMasterAction(page, name, 'publish');
  await expect(page.getByText('Опубліковано: 1.')).toBeVisible();
  await close();
}

export async function rejectMasterInAdmin(browser: Browser, name: string, reason: string) {
  const { page, close } = await openAdmin(browser);
  await runMasterAction(page, name, 'reject');
  await page.getByLabel(/Вкажіть причину/).fill(reason);
  await page.getByRole('button', { name: 'Підтвердити' }).click();
  await expect(page.getByText('Відхилено: 1.')).toBeVisible();
  await close();
}

export async function approveInAdmin(browser: Browser, listingId: number) {
  const { page, close } = await openAdmin(browser);
  await runListingAction(page, listingId, 'approve_listings');
  await expect(page.getByText('Опубліковано оголошень: 1.')).toBeVisible();
  await close();
}

export async function rejectInAdmin(browser: Browser, listingId: number, reason: string) {
  const { page, close } = await openAdmin(browser);
  await runListingAction(page, listingId, 'reject_with_reason');
  await page.getByLabel('Причина відхилення').fill(reason);
  await page.getByRole('button', { name: 'Відхилити', exact: true }).click();
  await expect(page.getByText('Відхилено оголошень: 1.')).toBeVisible();
  await close();
}
