/**
 * E2E: one listing goes through the whole C2C cycle (task 4.8, scenario 3).
 *
 * The listing is created by the test itself: seller, buyer and moderator (e2e_seed). Steps depend on each
 * other, so they are serial: if one step fails, the next ones do not run. Separate functions check
 * c2c-*.spec.ts of
 * tasks 4.1-4.7 (table in docs/TEST_CASES.md, «C2C»); their checks are not repeated here.
 * Price in hryvnia: an exchange rate may be missing on the e2e stack.
 */
import path from 'path';
import type { APIRequestContext, Browser, BrowserContext, Page } from '@playwright/test';
import { test, expect, storageStatePath, answerCookieBanner, type Role } from './fixtures';
import { fillContactPhone, fillSpecs, SELLER_VERIFIED_PHONE } from './helpers/listing-form';
import { LIQPAY_PRIVATE_KEY, pathOf, payInDialog, signedCallback } from './helpers/liqpay';
import { approveInAdmin } from './helpers/moderation';
import { expectNoRequest } from './helpers/network';

const FIXTURES = path.join(__dirname, 'fixtures');
const GUEST = { cookies: [], origins: [] };

type Own = { id: number; description: string; status: string; promoted_until: string | null };
type DealRow = { id: number; status: string; listing: { id: number }; seller: { id: number } };
type Tariff = { name: string; type: string; price: string; currency: string };

let flags: { c2c_enabled: boolean; c2c_public_posting_enabled: boolean; payments_enabled: boolean };

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const res = await ctx.get('/api/v1/site-settings/');
  expect(res.status()).toBe(200);
  flags = await res.json();
  await ctx.dispose();
});

test.beforeEach(() => {
  test.skip(!flags.c2c_enabled || !flags.c2c_public_posting_enabled, 'Подача C2C закрита на цьому стеку');
});

async function openAs(browser: Browser, role: Role): Promise<{ ctx: BrowserContext; page: Page }> {
  const ctx = await browser.newContext({ storageState: storageStatePath(role) });
  await answerCookieBanner(ctx);
  return { ctx, page: await ctx.newPage() };
}

async function ownListing(seller: APIRequestContext, description: string): Promise<Own> {
  const body = await (await seller.get('/api/v1/local/my-listings/')).json();
  const items: Own[] = Array.isArray(body) ? body : body.results;
  const found = items.find((l) => l.description === description);
  if (!found) throw new Error(`немає оголошення «${description}»`);
  return found;
}

const newDescription = (name: string, workerIndex: number) => `[E2E] ${name} ${workerIndex}-${Date.now() % 100000}`;

/** Submission through the form, as the seller does it. */
async function submitListing(page: Page, description: string, price: string) {
  await page.goto('/local/new');
  await page.getByLabel('Марка').fill('Skoda');
  await page.getByLabel('Модель').fill('Fabia');
  await page.getByLabel('Рік').fill('2011');
  await page.getByLabel('Пробіг, км').fill('150000');
  await fillSpecs(page);
  await page.getByLabel('Ціна').fill(price);
  await page.getByLabel('Валюта').selectOption('UAH');
  await page.getByRole('combobox', { name: 'Населений пункт *' }).fill('Вінниц');
  await page.getByRole('option', { name: /^Вінниця/ }).click();
  await page.getByLabel('Опис').fill(description);
  await fillContactPhone(page, SELLER_VERIFIED_PHONE);
  await page.locator('input[type=file]').setInputFiles([
    path.join(FIXTURES, 'car-1.jpg'), path.join(FIXTURES, 'car-2.jpg'),
  ]);
  await expect(page.getByText(/^2\/\d+ ·/)).toBeVisible();
  await page.getByRole('checkbox', { name: /правилами/ }).check();
  await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
  await page.getByRole('button', { name: 'Надіслати на модерацію' }).click();
  await expect(page.getByRole('heading', { name: 'Оголошення надіслано на модерацію' })).toBeVisible();
}

/** Listing or deal card in the cabinet: found by link, since names are the same across listings. */
const card = (page: Page, id: number) => page.locator('div.rounded-xl', { has: page.locator(`a[href="/local/${id}"]`) });

test.describe.serial('Full cycle: submission → moderation → search → phone → correspondence → deal', () => {
  let id = 0;
  let conversation = '';
  const question = `[E2E] Чи актуально? ${Date.now() % 100000}`;

  test('seller submits a listing with 2 photos: «На модерації», strangers do not see it', async ({ browser, api, request }, info) => {
    const { ctx, page } = await openAs(browser, 'seller');
    const description = newDescription('Повний цикл', info.workerIndex);
    await submitListing(page, description, '412345');
    const listing = await ownListing(await api('seller'), description);
    expect(listing.status).toBe('pending');
    id = listing.id;
    await page.goto('/me/local-listings');
    await expect(card(page, id).getByText('На модерації', { exact: true })).toBeVisible();
    await ctx.close();
    expect((await request.get(`/local/${id}`)).status()).toBe(404);
  });

  test('moderator approves: the listing is found in /ua by make and price, the card loads the thumbnail', async ({ browser, page, request }) => {
    await approveInAdmin(browser, id);
    const detail = await (await request.get(`/api/v1/local/listings/${id}/`)).json();
    const thumbnail: string = detail.images[0].thumbnail;
    expect(thumbnail).toBeTruthy();
    expect(thumbnail).not.toBe(detail.images[0].image);

    await page.goto('/ua');
    await page.getByLabel('Марка', { exact: true }).fill('Skoda');
    await page.getByLabel('Ціна від', { exact: true }).fill('412000');
    await page.getByLabel('Ціна до', { exact: true }).fill('413000');
    await expect(page).toHaveURL(/price_max=413000/);
    const found = page.getByRole('article').filter({ has: page.locator(`a[href="/local/${id}"]`) });
    await expect(found).toBeVisible();
    const src = decodeURIComponent((await found.getByRole('img').first().getAttribute('src')) ?? '');
    expect(src).toContain(thumbnail.split('/').pop());
  });

  test('buyer adds to favorites, sees the phone and writes to the seller', async ({ browser }) => {
    const { ctx, page } = await openAs(browser, 'buyer');
    await page.goto(`/local/${id}`);
    const added = page.waitForResponse((r) => r.url().endsWith('/api/v1/favorites/') && r.request().method() === 'POST');
    await page.getByRole('button', { name: 'Додати в обране' }).first().click();
    expect((await added).status()).toBe(201);
    await page.getByRole('button', { name: 'Показати телефон' }).click();
    await expect(page.getByRole('link', { name: SELLER_VERIFIED_PHONE })).toHaveAttribute('href', `tel:${SELLER_VERIFIED_PHONE}`);

    await page.getByRole('button', { name: 'Написати продавцю' }).click();
    await page.getByLabel('Ваше перше повідомлення').fill(question);
    await page.getByRole('button', { name: 'Надіслати' }).click();
    await expect(page).toHaveURL(/\/me\/messages\?conv=\d+/);
    conversation = new URL(page.url()).searchParams.get('conv')!;

    await page.goto('/me/favorites');
    await expect(page.locator(`a[href="/local/${id}"]`).first()).toBeVisible();
    await ctx.close();
  });

  test('seller sees the unread item and replies, buyer gets the reply', async ({ browser }) => {
    const seller = await openAs(browser, 'seller');
    await seller.page.goto('/me/messages');
    const thread = seller.page.getByRole('button').filter({ hasText: question });
    await expect(thread.getByText('1', { exact: true })).toBeVisible();
    await thread.click();
    await expect(seller.page.locator('p', { hasText: question })).toBeVisible();
    const answer = question.replace('Чи актуально?', 'Так, актуально');
    await seller.page.getByRole('textbox', { name: 'Повідомлення' }).fill(answer);
    await seller.page.getByRole('button', { name: 'Надіслати' }).click();
    await expect(seller.page.locator('p', { hasText: answer })).toBeVisible();
    await seller.ctx.close();

    const buyer = await openAs(browser, 'buyer');
    await buyer.page.goto(`/me/messages?conv=${conversation}`);
    await expect(buyer.page.locator('p', { hasText: answer })).toBeVisible();
    await buyer.ctx.close();
  });

  test('deal: seller picks the buyer, the buyer confirms and leaves a review, rating is updated', async ({ browser, api }) => {
    const seller = await openAs(browser, 'seller');
    await seller.page.goto('/me/local-listings');
    await card(seller.page, id).getByRole('button', { name: /Позначити проданим/ }).click();
    // Only one buyer wrote, so there is one in the list.
    const buyers = seller.page.getByRole('dialog').locator('div.space-y-2 button');
    await expect(buyers).toHaveCount(1);
    await buyers.click();
    await expect(seller.page.getByText('Пропозицію угоди надіслано покупцю!')).toBeVisible();

    const buyerApi = await api('buyer');
    const deals: DealRow[] = await (await buyerApi.get('/api/v1/deals/')).json();
    const sellerId = deals.find((d) => d.listing.id === id)!.seller.id;
    const rating = async () => (await buyerApi.get(`/api/v1/deals/seller-rating/${sellerId}/`)).json();
    const before = await rating();

    const buyer = await openAs(browser, 'buyer');
    await buyer.page.goto('/me/deals');
    const deal = card(buyer.page, id);
    await deal.getByRole('button', { name: 'Підтвердити угоду' }).click();
    await expect(deal.getByText('Підтверджено', { exact: true })).toBeVisible();
    await deal.getByRole('radio', { name: '5 з 5' }).click();
    await deal.getByRole('button', { name: 'Надіслати відгук' }).click();
    await expect(deal.getByText('Ваш відгук:')).toBeVisible();
    const after = await rating();
    expect(after.review_count).toBe(before.review_count + 1);
    expect(after.confirmed_deal_count).toBe(before.confirmed_deal_count + 1);

    await seller.page.goto('/me/local-listings');
    await seller.page.getByRole('tab', { name: 'Архів' }).click();
    await expect(card(seller.page, id).getByText('Продано', { exact: true })).toBeVisible();
    await seller.ctx.close();
    await buyer.ctx.close();
  });

  test('sold car page without phone and correspondence, contact is not given out', async ({ page, api }) => {
    await expectNoRequest(page, (r) => /\/contact\//.test(r.url()), async () => {
      await page.goto(`/local/${id}`);
      await expect(page.getByTestId('sold-banner')).toContainText('Продано');
      await expect(page.getByRole('button', { name: 'Показати телефон' })).toHaveCount(0);
      await expect(page.getByRole('button', { name: 'Написати продавцю' })).toHaveCount(0);
    });
    expect((await (await api('buyer')).get(`/api/v1/local/listings/${id}/contact/`)).status()).toBe(404);
  });
});

test.describe.serial('Promotion of a just-published listing', () => {
  let id = 0;
  let tariff: Tariff;

  test.beforeEach(async ({ request }) => {
    test.skip(!flags.payments_enabled, 'Платні послуги вимкнені на цьому стеку (PAYMENTS_ENABLED=false)');
    test.skip(!LIQPAY_PRIVATE_KEY, 'E2E_LIQPAY_PRIVATE_KEY не задано (e2e-ключ береться з .env.e2e)');
    const config = await (await request.get('/api/v1/payments/config/')).json();
    test.skip(!config.configured || !config.sandbox, 'LiqPay у sandbox не налаштований на цьому стеку');
    const tariffs: Tariff[] = await (await request.get('/api/v1/local/tariffs/')).json();
    tariff = tariffs.find((t) => t.type === 'top')!;
    expect(tariff, 'e2e_seed: активний тариф ТОП').toBeTruthy();
  });

  // The seller has a limit of ads, and the specs after this one submit theirs.
  test.afterAll(async ({ playwright, baseURL }) => {
    if (!id) return;
    const seller = await playwright.request.newContext({ baseURL, storageState: storageStatePath('seller') });
    await seller.get('/api/v1/auth/csrf/');
    const csrf = (await seller.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
    const deleted = await seller.delete(`/api/v1/local/listings/${id}/`, { headers: { 'X-CSRFToken': csrf } });
    expect(deleted.ok(), `видалення оголошення ${id}: HTTP ${deleted.status()}`).toBeTruthy();
    await seller.dispose();
  });

  /** «ТОП» on the card → payment → callback with this amount → return via result_url. */
  async function payForTop(page: Page, request: APIRequestContext, amount?: string) {
    await page.goto('/me/local-listings');
    await card(page, id).getByRole('button', { name: /ТОП/ }).click();
    const checkout = await payInDialog(page, page.getByRole('dialog'), tariff.name);
    expect(checkout.amount).toBe(tariff.price);
    await request.post(pathOf(checkout.serverUrl), {
      form: signedCallback({
        order_id: checkout.orderId, status: 'success', amount: amount ?? checkout.amount, currency: checkout.currency,
      }),
    });
    await page.goto(pathOf(checkout.resultUrl));
  }

  const promotedUntil = async (request: APIRequestContext) =>
    (await (await request.get(`/api/v1/local/listings/${id}/`)).json()).promoted_until as string | null;

  test('second listing submitted and approved', async ({ browser, api }, info) => {
    const { ctx, page } = await openAs(browser, 'seller');
    const description = newDescription('Просування', info.workerIndex);
    await submitListing(page, description, '398765');
    await ctx.close();
    id = (await ownListing(await api('seller'), description)).id;
    await approveInAdmin(browser, id);
  });

  test('bypass: a signed callback with someone else\'s amount does not give TOP', async ({ browser, request }) => {
    const { ctx, page } = await openAs(browser, 'seller');
    await payForTop(page, request, '0.01');
    await expect(page.getByTestId('payment-status')).toHaveText('Оплата не пройшла');
    expect(await promotedUntil(request)).toBeNull();
    await ctx.close();
  });

  test('success: tariff amount → «Оплату отримано», in the catalog only TOP is before it', async ({ browser, request }) => {
    const { ctx, page } = await openAs(browser, 'seller');
    await payForTop(page, request);
    await expect(page.getByTestId('payment-status')).toHaveText('Оплату отримано, просування застосовано');
    await expect(card(page, id).locator('span').filter({ hasText: /^ТОП$/ })).toBeVisible();
    await ctx.close();

    // The API, not /ua: the page without filters is cached for a minute (see c2c-promotion.spec.ts).
    const items: Own[] = (await (await request.get('/api/v1/local/listings/')).json()).results;
    const position = items.findIndex((l) => l.id === id);
    expect(position).toBeGreaterThanOrEqual(0);
    for (const item of items.slice(0, position + 1)) {
      expect(new Date(item.promoted_until ?? 0).getTime()).toBeGreaterThan(Date.now());
    }
  });
});

test.describe('Guest on closed actions', () => {
  test.use({ storageState: GUEST });

  test('bypass: «Написати продавцю» leads to /login, no request to create a dialog', async ({ page, api }) => {
    const body = await (await (await api('seller')).get('/api/v1/local/my-listings/')).json();
    const items: Own[] = Array.isArray(body) ? body : body.results;
    const active = items.find((l) => l.description.startsWith('[E2E] Skoda Octavia (active)'))!;
    await page.goto(`/local/${active.id}`);
    await expectNoRequest(
      page,
      (r) => r.method() === 'POST' && r.url().includes('/api/v1/messages/'),
      async () => {
        await page.getByRole('button', { name: 'Написати продавцю' }).click();
        await expect(page).toHaveURL(/\/login/);
      },
    );
  });
});
