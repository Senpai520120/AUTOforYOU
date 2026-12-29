/**
 * E2E: complaint about a person (ROADMAP 9.26) from the dialog and from the seller's page, reading of the
 * dialog by a moderator.
 * E2E stack: C2C_ENABLED=true, C2C_PUBLIC_POSTING_ENABLED=true. Data - e2e_seed: active «[E2E] Skoda Octavia»
 * of the seller seller. New-account limits on the e2e stack are disabled (E2E_RELAX_THROTTLES); they are
 * checked by Django tests.
 */
import type { APIRequestContext } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

async function sellerListing(api: (role: 'seller') => Promise<APIRequestContext>) {
  const seller = await api('seller');
  const body = await (await seller.get('/api/v1/local/my-listings/')).json();
  const items: { id: number; description: string }[] = Array.isArray(body) ? body : body.results;
  const found = items.find((l) => l.description.startsWith('[E2E] Skoda Octavia'));
  if (!found) throw new Error('e2e_seed: немає active-оголошення продавця');
  const detail = await (await seller.get(`/api/v1/local/listings/${found.id}/`)).json();
  return { id: found.id, sellerId: detail.seller_id as number };
}

test.describe('Complaints about users (9.26)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('success: the buyer complains from the dialog, a moderator opens this correspondence', async ({ page, api, browser }) => {
    const { id } = await sellerListing(api);
    const buyer = await api('buyer');
    const stamp = `[E2E] Скарга ${Date.now()}`;
    const started = await buyer.post('/api/v1/messages/start/', {
      data: { listing_type: 'local', listing_id: id, text: stamp },
    });
    expect(started.ok()).toBeTruthy();
    const { conversation_id: conversationId } = await started.json();

    await page.goto(`/me/messages?conv=${conversationId}`);
    await page.getByRole('button', { name: 'Поскаржитися' }).click();
    const dialog = page.getByRole('dialog', { name: 'Поскаржитися на користувача' });
    await dialog.getByLabel('Причина').selectOption({ label: 'Інше' });
    await dialog.getByLabel('Що сталося?').fill(`${stamp}: просить передоплату`);
    const response = page.waitForResponse(
      (r) => r.url().endsWith('/api/v1/reports/users/') && r.request().method() === 'POST');
    await dialog.getByRole('button', { name: 'Подати скаргу' }).click();
    expect((await response).status()).toBe(201);
    await expect(dialog.getByText('Скаргу подано.')).toBeVisible();

    const context = await browser.newContext({
      baseURL: test.info().project.use.baseURL, storageState: { cookies: [], origins: [] },
    });
    const admin = await context.newPage();
    await admin.goto('/admin/login/?next=/admin/reports/report/%3Fstatus__exact%3Dnew');
    await admin.getByLabel(/email|користувач|username/i).fill('moderator@e2e.test');
    await admin.getByLabel(/пароль|password/i).fill(process.env.E2E_PASSWORD ?? '');
    await admin.getByRole('button', { name: /увійти|log in/i }).click();
    await admin.getByRole('row').filter({ hasText: 'buyer@e2e.test' })
      .getByRole('link', { name: 'Переглянути' }).click();
    await expect(admin.getByRole('heading', { name: /Листування за скаргою/ })).toBeVisible();
    await expect(admin.getByText(stamp, { exact: true })).toBeVisible();
    await context.close();
  });

  test('success: a complaint from the seller page', async ({ browser, api }) => {
    const { sellerId } = await sellerListing(api);
    // Another account than in the test above: one open complaint per pair.
    const context = await browser.newContext({ storageState: storageStatePath('dealer') });
    await context.addInitScript(() => window.localStorage.setItem('cookie_consent', 'necessary'));
    const page = await context.newPage();
    await page.goto(`/sellers/${sellerId}`);
    await page.getByRole('button', { name: 'Поскаржитися' }).click();
    const dialog = page.getByRole('dialog', { name: 'Поскаржитися на користувача' });
    await dialog.getByLabel('Причина').selectOption({ label: 'Шахрайство' });
    await dialog.getByRole('button', { name: 'Подати скаргу' }).click();
    await expect(dialog.getByText('Скаргу подано.')).toBeVisible();
    await context.close();
  });

  test('bypass: a foreign dialog gives 404, your own gives 400', async ({ api }) => {
    const buyer = await api('buyer');
    const list = await (await buyer.get('/api/v1/messages/conversations/')).json();
    const conversation = list.results[0].id;
    const stranger = await api('broker');
    const foreign = await stranger.post('/api/v1/reports/users/', { data: { conversation, reason: 'spam' } });
    expect(foreign.status()).toBe(404);
    const { sellerId } = await sellerListing(api);
    const seller = await api('seller');
    const self = await seller.post('/api/v1/reports/users/', { data: { user: sellerId, reason: 'spam' } });
    expect(self.status()).toBe(400);
  });

  test('bypass: on your own seller page there is no complaint button', async ({ browser, api }) => {
    const { sellerId } = await sellerListing(api);
    const context = await browser.newContext({ storageState: storageStatePath('seller') });
    const page = await context.newPage();
    const me = page.waitForResponse((r) => r.url().endsWith('/api/v1/auth/profile/') && r.ok());
    await page.goto(`/sellers/${sellerId}`);
    await me;
    await expect(page.getByTestId('seller-profile')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Поскаржитися' })).toHaveCount(0);
    await context.close();
  });
});
