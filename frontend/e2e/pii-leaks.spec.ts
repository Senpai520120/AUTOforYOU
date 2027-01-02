/**
 * E2E: PII does not leak through API serializers and SSR (task 1.9).
 * An owner without a name sees the card management via is_owner; the seller's email/phone/email local part
 * do not get into the SSR HTML, the «sold» modal and /me/deals.
 */
import type { APIRequestContext } from '@playwright/test';
import { test, expect, storageStatePath, answerCookieBanner } from './fixtures';
import { SELLER_VERIFIED_PHONE } from './helpers/listing-form';

const SELLER_EMAIL = 'seller@e2e.test';
const BUYER_EMAIL = 'buyer@e2e.test';
// 10.23: the listing phone = the verified number of the owner (seller from e2e_seed)
const PHONE = SELLER_VERIFIED_PHONE;

async function activeListingId(api: APIRequestContext) {
  const resp = await api.get('/api/v1/local/my-listings/');
  expect(resp.status()).toBe(200);
  const body = await resp.json();
  const rows = Array.isArray(body) ? body : body.results;
  const row = rows.find((l: { status: string; description: string }) =>
    l.status === 'active' && l.description.startsWith('[E2E] Skoda Octavia')); // on it there is a buyer↔seller dialog from e2e_seed
  expect(row).toBeTruthy();
  return row.id as number;
}

test.describe('Owner and buyer of a C2C listing', () => {
  test('an owner without a name sees «Редагувати»; the buyer sees the phone; SSR without PII', async ({ browser, api, request }) => {
    const sellerApi = await api('seller');
    const id = await activeListingId(sellerApi);
    const patched = await sellerApi.patch(`/api/v1/local/listings/${id}/`, { data: { contact_phone: PHONE } });
    expect(patched.status()).toBe(200);

    // Owner (without first or last name): the manage button comes via is_owner.
    const ownerCtx = await browser.newContext({ storageState: storageStatePath('seller') });
    const ownerPage = await ownerCtx.newPage();
    await answerCookieBanner(ownerPage);
    await ownerPage.goto(`/local/${id}`);
    await expect(ownerPage.getByRole('link', { name: 'Редагувати' })).toBeVisible();
    await ownerCtx.close();

    // Buyer: no management, the phone appears behind a button.
    const buyerCtx = await browser.newContext({ storageState: storageStatePath('buyer') });
    const buyerPage = await buyerCtx.newPage();
    await answerCookieBanner(buyerPage);
    await buyerPage.goto(`/local/${id}`);
    await expect(buyerPage.getByRole('link', { name: 'Редагувати' })).toHaveCount(0);
    await buyerPage.getByRole('button', { name: 'Показати телефон' }).click();
    await expect(buyerPage.getByRole('link', { name: PHONE })).toBeVisible();
    await buyerCtx.close();

    // SSR HTML (guest): no phone, no email, no email local part.
    const html = await (await request.get(`/local/${id}`)).text();
    expect(html).not.toContain(PHONE);
    expect(html).not.toContain(PHONE.slice(1));
    expect(html).not.toContain(SELLER_EMAIL);
    expect(html).not.toContain('seller@');
    expect(html).toContain('Користувач');
  });

  test('the «sold» modal and /me/deals do not show the interlocutor email', async ({ browser, api }) => {
    const sellerApi = await api('seller');
    const id = await activeListingId(sellerApi);

    const sellerCtx = await browser.newContext({ storageState: storageStatePath('seller') });
    const sellerPage = await sellerCtx.newPage();
    await answerCookieBanner(sellerPage);
    await sellerPage.goto('/me/local-listings');
    const row = sellerPage.locator('div.rounded-xl', { has: sellerPage.locator(`a[href="/local/${id}"]`) }).last();
    await row.getByRole('button', { name: /Позначити проданим/ }).click();
    const modal = sellerPage.getByRole('heading', { name: 'Позначити як продано' }).locator('xpath=ancestor::div[1]');
    await expect(modal.getByRole('button', { name: 'Користувач' }).first()).toBeVisible();
    await expect(sellerPage.locator('body')).not.toContainText(BUYER_EMAIL);
    await expect(sellerPage.locator('body')).not.toContainText('buyer@');
    await sellerCtx.close();

    // Deal (repeated run → 400, this is normal): the buyer sees the seller without email.
    await sellerApi.post('/api/v1/deals/', { data: { listing_id: id, buyer_id: await buyerId(api) } });
    const buyerCtx = await browser.newContext({ storageState: storageStatePath('buyer') });
    const buyerPage = await buyerCtx.newPage();
    await answerCookieBanner(buyerPage);
    await buyerPage.goto('/me/deals');
    const dealCard = buyerPage.locator('div.rounded-xl', { has: buyerPage.locator(`a[href="/local/${id}"]`) }).last();
    await expect(dealCard.getByText('Продавець: Користувач')).toBeVisible();
    // the panel of the cabinet shows the buyer their own email, a deal shows nobody's
    await expect(dealCard).not.toContainText('@');
    await expect(buyerPage.locator('body')).not.toContainText('seller@');
    await expect(buyerPage.locator('body')).not.toContainText(SELLER_EMAIL);
    await buyerCtx.close();
  });
});

async function buyerId(api: (role: 'buyer') => Promise<APIRequestContext>) {
  const resp = await (await api('buyer')).get('/api/v1/auth/profile/');
  expect(resp.status()).toBe(200);
  return (await resp.json()).id as number;
}

test('listing-buyers: guest 401, buyer 404', async ({ api, request }) => {
  const id = await activeListingId(await api('seller'));
  expect((await request.get(`/api/v1/deals/listing-buyers/${id}/`)).status()).toBe(401);
  expect((await (await api('buyer')).get(`/api/v1/deals/listing-buyers/${id}/`)).status()).toBe(404);
});
