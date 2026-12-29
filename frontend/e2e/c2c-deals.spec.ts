/**
 * E2E: deal rules (task 4.6; 23-P38).
 *
 * Data — e2e_seed `_lifecycle_listings`: active "[E2E] Lifecycle LcDealOk / LcDealCancel / LcDealRace" of
 * user
 * `lifecycle` (seller) with a dialog with `buyer`; each listing is used by one scenario. Third party —
 * `dealer`.
 * The e2e stack is built anew on each run (scripts/e2e-cleanup.sh).
 */
import type { APIRequestContext, Page } from '@playwright/test';
import { test, expect, storageStatePath, answerCookieBanner } from './fixtures';

type Item = { id: number; model: string };
type DealRow = { id: number; status: string; listing: { id: number; model: string }; seller: { id: number } };

async function listingId(owner: APIRequestContext, model: string): Promise<number> {
  const body = await (await owner.get('/api/v1/local/my-listings/')).json();
  const items: Item[] = Array.isArray(body) ? body : body.results;
  const found = items.find((l) => l.model === model);
  if (!found) throw new Error(`e2e_seed: немає оголошення Lifecycle ${model}`);
  return found.id;
}

async function dealFor(buyer: APIRequestContext, model: string): Promise<DealRow> {
  const deals: DealRow[] = await (await buyer.get('/api/v1/deals/')).json();
  const found = deals.find((d) => d.listing.model === model);
  if (!found) throw new Error(`немає угоди по ${model}`);
  return found;
}

const card = (page: Page, model: string) =>
  page.locator('div.rounded-xl', { has: page.getByRole('link', { name: new RegExp(`Lifecycle ${model} `) }) });

/** In the seller's cabinet, the seller picks the only buyer in the «Позначити проданим» dialog. */
async function proposeViaUi(page: Page, model: string) {
  await page.goto('/me/local-listings');
  await card(page, model).getByRole('button', { name: /Позначити проданим/ }).click();
  const dialog = page.getByRole('dialog');
  await dialog.locator('div.space-y-2 button').first().click();
  await expect(page.getByText('Пропозицію угоди надіслано покупцю!')).toBeVisible();
}

test.describe('Deals: transition rules (4.6)', () => {
  test.beforeEach(async ({ request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
  });

  test('a closed «sold» window does not open again when the buyers arrive', async ({ browser }) => {
    const sellerCtx = await browser.newContext({ storageState: storageStatePath('lifecycle') });
    await answerCookieBanner(sellerCtx);
    const page = await sellerCtx.newPage();
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route('**/api/v1/deals/listing-buyers/*/', async (route) => {
      await held;
      await route.fulfill({ json: [{ id: 1, display_name: '[E2E] Покупець' }] });
    });
    await page.goto('/me/local-listings');
    await card(page, 'LcDealRace').getByRole('button', { name: 'Позначити проданим' }).click();
    const dialog = page.getByRole('dialog', { name: 'Позначити як продано' });
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    const answered = page.waitForResponse('**/api/v1/deals/listing-buyers/*/');
    release();
    await (await answered).finished();
    // The answer is handled by now: the page has had a frame to draw it.
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve))));
    await expect(dialog).toHaveCount(0);
    await sellerCtx.close();
  });

  test('success: offer → confirmation → «Продано» → 5★ review updates the rating', async ({ browser, api }) => {
    const sellerCtx = await browser.newContext({ storageState: storageStatePath('lifecycle') });
    const buyerCtx = await browser.newContext({ storageState: storageStatePath('buyer') });
    await answerCookieBanner(sellerCtx);
    await answerCookieBanner(buyerCtx);
    const seller = await sellerCtx.newPage();
    const buyer = await buyerCtx.newPage();

    await proposeViaUi(seller, 'LcDealOk');

    await buyer.goto('/me/deals');
    await buyer.getByRole('button', { name: 'Підтвердити угоду' }).first().click();
    await expect(buyer.getByText('Підтверджено', { exact: true }).first()).toBeVisible();

    await seller.goto('/me/local-listings');
    await seller.getByRole('tab', { name: 'Архів' }).click();
    await expect(card(seller, 'LcDealOk').getByText('Продано', { exact: true })).toBeVisible();

    await buyer.getByRole('radio', { name: '5 з 5' }).first().click();
    await buyer.getByRole('button', { name: 'Надіслати відгук' }).first().click();
    await expect(buyer.getByText('Ваш відгук:')).toBeVisible();

    const deal = await dealFor(await api('buyer'), 'LcDealOk');
    const rating = await (await (await api('buyer')).get(`/api/v1/deals/seller-rating/${deal.seller.id}/`)).json();
    expect(rating.review_count).toBeGreaterThanOrEqual(1);
    expect(rating.confirmed_deal_count).toBeGreaterThanOrEqual(1);
    await sellerCtx.close();
    await buyerCtx.close();
  });

  test('bypass: buyer refuses → «Скасовано» on both, repeated offer passes, a third party cannot confirm', async ({ browser, api }) => {
    const sellerCtx = await browser.newContext({ storageState: storageStatePath('lifecycle') });
    const buyerCtx = await browser.newContext({ storageState: storageStatePath('buyer') });
    await answerCookieBanner(sellerCtx);
    await answerCookieBanner(buyerCtx);
    const seller = await sellerCtx.newPage();
    const buyer = await buyerCtx.newPage();

    await proposeViaUi(seller, 'LcDealCancel');
    const first = await dealFor(await api('buyer'), 'LcDealCancel');

    // Outsider cannot confirm: 404 (the deal is invisible), status unchanged.
    const outsider = await (await api('dealer')).post(`/api/v1/deals/${first.id}/confirm/`);
    expect(outsider.status()).toBe(404);
    expect((await dealFor(await api('buyer'), 'LcDealCancel')).status).toBe('proposed');

    await buyer.goto('/me/deals');
    await buyer.getByRole('button', { name: 'Відхилити' }).first().click();
    await expect(buyer.getByText('Скасовано', { exact: true }).first()).toBeVisible();

    await seller.goto('/me/deals');
    await expect(seller.getByText('Скасовано', { exact: true }).first()).toBeVisible();

    // The seller can propose to the same buyer again.
    await proposeViaUi(seller, 'LcDealCancel');
    const deals: DealRow[] = await (await (await api('buyer')).get('/api/v1/deals/')).json();
    const mine = deals.filter((d) => d.listing.model === 'LcDealCancel');
    expect(mine.map((d) => d.status).sort()).toEqual(['cancelled', 'proposed']);
    await sellerCtx.close();
    await buyerCtx.close();
  });

  test('error: confirming an already cancelled deal shows the server text, repeated via API → 400', async ({ browser, api }) => {
    const sellerApi = await api('lifecycle');
    const buyerApi = await api('buyer');
    const id = await listingId(sellerApi, 'LcDealRace');
    const buyerId = (await (await sellerApi.get(`/api/v1/deals/listing-buyers/${id}/`)).json())[0].id;
    const created = await sellerApi.post('/api/v1/deals/', { data: { listing_id: id, buyer_id: buyerId } });
    expect(created.status()).toBe(201);
    const deal = await created.json();

    const buyerCtx = await browser.newContext({ storageState: storageStatePath('buyer') });
    await answerCookieBanner(buyerCtx);
    const buyer = await buyerCtx.newPage();
    await buyer.goto('/me/deals');
    await expect(buyer.getByRole('button', { name: 'Підтвердити угоду' }).first()).toBeVisible();

    // The seller cancels while the buyer still has the stale page open.
    expect((await sellerApi.post(`/api/v1/deals/${deal.id}/cancel/`)).status()).toBe(200);
    await buyer.getByRole('button', { name: 'Підтвердити угоду' }).first().click();
    await expect(buyer.locator('main').getByRole('alert')).toContainText('Угода не в статусі «Запропоновано».');

    // Repeated cancel of a cancelled deal: 400 with the server text.
    const again = await sellerApi.post(`/api/v1/deals/${deal.id}/cancel/`);
    expect(again.status()).toBe(400);
    expect((await again.json()).detail).toBe('Угоду вже скасовано.');
    await buyerCtx.close();
  });
});
