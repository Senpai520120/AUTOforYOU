/**
 * E2E: blocking the other person and a price drop in favorites (ROADMAP 9.14).
 * Stack: C2C_ENABLED=true. The block is between the seller and the dealer, a pair no other spec writes from.
 */
import type { APIRequestContext } from '@playwright/test';
import { test, expect, storageStatePath, answerCookieBanner } from './fixtures';
import { approveInAdmin } from './helpers/moderation';
import { publishedWithPrices, reprice } from './helpers/priced-listing';

const BLOCKED_TEXT = 'Зв’язатися з цим користувачем неможливо.';
// USD prices no other spec filters by; the drop is above the 3% the badge needs.
const PRICE_WHEN_ADDED = '873000';
const PRICE_AFTER_CUT = '830000';

async function sellerListingId(request: APIRequestContext, description: string): Promise<number> {
  const response = await request.get('/api/v1/local/my-listings/');
  expect(response.status()).toBe(200);
  const body = await response.json();
  const items: { id: number; description: string }[] = Array.isArray(body) ? body : body.results;
  const found = items.find(l => l.description.startsWith(description));
  if (!found) throw new Error(`e2e_seed: no active seller ad "${description}"`);
  return found.id;
}

/** 201 for a new dialog, 200 when an earlier run already opened it. */
async function startDialog(request: APIRequestContext, listingId: number): Promise<number> {
  const response = await request.post('/api/v1/messages/start/', {
    data: { listing_type: 'local', listing_id: listingId, text: '[E2E] Добрий день' },
  });
  expect(response.ok()).toBe(true);
  return (await response.json()).conversation_id;
}

test.describe('Block in a dialog (9.14)', () => {
  test('block, refusal, direct API bypass, unblock', async ({ browser, api }) => {
    const sellerCtx = await browser.newContext({ storageState: storageStatePath('seller') });
    const dealerCtx = await browser.newContext({ storageState: storageStatePath('dealer') });
    await answerCookieBanner(sellerCtx);
    await answerCookieBanner(dealerCtx);
    // Bearer contexts for direct calls: with cookie auth a write without the CSRF header is refused for another reason.
    const sellerApi = await api('seller');
    const dealerApi = await api('dealer');
    const listingId = await sellerListingId(sellerApi, '[E2E] Skoda Octavia');
    const convId = await startDialog(dealerApi, listingId);

    try {
      const seller = await sellerCtx.newPage();
      await seller.setViewportSize({ width: 375, height: 800 });
      await seller.goto(`/me/messages?conv=${convId}`);
      await seller.getByRole('button', { name: 'Заблокувати', exact: true }).press('Enter');
      const dialog = seller.getByRole('dialog', { name: 'Заблокувати користувача?' });
      await dialog.getByRole('button', { name: 'Заблокувати', exact: true }).click();
      await expect(seller.getByRole('button', { name: 'Розблокувати' })).toBeFocused();
      await expect(seller.getByRole('textbox', { name: 'Повідомлення' })).toHaveCount(0);

      const dealer = await dealerCtx.newPage();
      await dealer.goto(`/me/messages?conv=${convId}`);
      await dealer.getByRole('textbox', { name: 'Повідомлення' }).fill('[E2E] Ще раз');
      await dealer.getByRole('button', { name: 'Надіслати' }).click();
      await expect(dealer.getByRole('alert').filter({ hasText: BLOCKED_TEXT })).toBeVisible();

      const bypass = await dealerApi.post('/api/v1/messages/start/', {
        data: { listing_type: 'local', listing_id: listingId, text: '[E2E] Обхід' },
      });
      expect(bypass.status()).toBe(403);
      expect((await bypass.json()).detail).toBe(BLOCKED_TEXT);

      await seller.getByRole('button', { name: 'Розблокувати' }).click();
      await expect(seller.getByRole('button', { name: 'Заблокувати', exact: true })).toBeFocused();
      await expect(seller.getByRole('textbox', { name: 'Повідомлення' })).toBeVisible();
    } finally {
      // Unblocking twice is harmless, so a failure anywhere above leaves no block behind.
      const unblocked = await sellerApi.delete(`/api/v1/messages/conversations/${convId}/block/`);
      expect(unblocked.status()).toBe(200);
      await sellerCtx.close();
      await dealerCtx.close();
    }
  });
});

test.describe('Price drop in favorites (9.14)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('a cut approved after the ad was added is shown with both prices', async ({ browser, page, api }) => {
    test.slow(); // two moderator logins
    const seller = await api('seller');
    const buyer = await api('buyer');
    const id = await publishedWithPrices(browser, seller, [PRICE_WHEN_ADDED], 'favorite price drop');
    const target = { listing_type: 'local', listing_id: id };
    expect((await buyer.post('/api/v1/favorites/', { data: target })).status()).toBe(201);

    try {
      await reprice(seller, id, PRICE_AFTER_CUT);
      await approveInAdmin(browser, id);

      await page.goto('/me/favorites');
      const card = page.getByRole('listitem').filter({ has: page.locator(`a[href="/local/${id}"]`) });
      await expect(card).toContainText(/Ціна знизилась на 43\s000 USD/);
      await expect(card).toContainText(/було 873\s000, стало 830\s000 USD/);
    } finally {
      expect((await buyer.delete(`/api/v1/favorites/?listing_type=local&listing_id=${id}`)).status()).toBe(200);
    }
  });
});
