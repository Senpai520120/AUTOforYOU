/**
 * E2E: the rest of task 9.14: tabs of «Мої оголошення», photos in a dialog, payment confirmation.
 * Stack: C2C_ENABLED=true, PAYMENTS_ENABLED=true. Data: e2e_seed («[E2E] Skoda Octavia», payments E2E-PAY-*).
 */
import type { APIRequestContext } from '@playwright/test';
import { test, expect, storageStatePath, answerCookieBanner } from './fixtures';

// 1x1 PNG: the server re-encodes it like any photo.
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC', 'base64',
);
const photo = (name: string) => ({ name, mimeType: 'image/png', buffer: PNG });

async function sellerListingId(request: APIRequestContext): Promise<number> {
  const response = await request.get('/api/v1/local/my-listings/?section=active');
  expect(response.status()).toBe(200);
  const items: { id: number; description: string }[] = (await response.json()).results;
  const found = items.find(l => l.description.startsWith('[E2E] Skoda Octavia'));
  if (!found) throw new Error('e2e_seed: no active seller ad "[E2E] Skoda Octavia"');
  return found.id;
}

test.describe('Tabs of My listings (9.14) @mobile', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('the tab lives in the URL and shows its own ads with the counter', async ({ page, api }) => {
    const { counts } = await (await (await api('seller')).get('/api/v1/local/my-listings/')).json();

    await page.goto('/me/local-listings');
    await page.getByRole('tab', { name: `Активні: ${counts.active}` }).click();
    await expect(page).toHaveURL(/\?tab=active$/);
    await expect(page.getByRole('link', { name: /Skoda Octavia/ })).toBeVisible();

    await page.reload();
    await expect(page.getByRole('tab', { name: /^Активні/ })).toHaveAttribute('aria-selected', 'true');
  });

  test('an empty tab says what to do; an unknown tab is refused by the API', async ({ page, api }) => {
    await page.route('**/api/v1/local/my-listings/?section=draft*', route => route.fulfill({
      json: { count: 0, next: null, previous: null, results: [] },
    }));
    await page.goto('/me/local-listings?tab=draft');
    await expect(page.getByText('Чернеток немає')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Подати оголошення' })).toBeVisible();

    expect((await (await api('seller')).get('/api/v1/local/my-listings/?section=all')).status()).toBe(400);
  });
});

test.describe('Photos in a dialog (9.14)', () => {
  test('send photos without text; a stranger cannot open the file', async ({ browser, api, request }) => {
    const sellerApi = await api('seller');
    const buyerApi = await api('buyer');
    const started = await buyerApi.post('/api/v1/messages/start/', {
      data: { listing_type: 'local', listing_id: await sellerListingId(sellerApi), text: '[E2E] Добрий день' },
    });
    expect(started.ok()).toBe(true);
    const convId = (await started.json()).conversation_id;

    const buyerCtx = await browser.newContext({ storageState: storageStatePath('buyer') });
    await answerCookieBanner(buyerCtx);
    const page = await buyerCtx.newPage();
    await page.setViewportSize({ width: 375, height: 800 });
    await page.goto(`/me/messages?conv=${convId}`);
    const input = page.getByLabel('Фото до повідомлення');

    await input.setInputFiles({ name: 'note.txt', mimeType: 'text/plain', buffer: Buffer.from('x') });
    await expect(page.getByRole('alert').filter({ hasText: 'JPEG, PNG або WEBP' })).toBeVisible();

    await input.setInputFiles([photo('one.png'), photo('two.png')]);
    await page.getByRole('button', { name: 'Прибрати фото two.png' }).click();
    const sent = page.waitForResponse(r => r.url().includes(`/conversations/${convId}/`) && r.request().method() === 'POST');
    await page.getByRole('button', { name: 'Надіслати' }).click();
    const message = await (await sent).json();
    expect(message.images).toHaveLength(1);

    const thumbnail = page.getByRole('log').locator(`img[src$="${message.images[0].thumbnail_url}"]`);
    await expect.poll(() => thumbnail.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);

    const url = message.images[0].url;
    expect((await sellerApi.get(url)).status()).toBe(200);
    expect((await (await api('dealer')).get(url)).status()).toBe(404);
    expect((await request.get(url, { headers: { Authorization: '' } })).status()).toBe(401);

    // A second message: the viewer goes through the photos of the whole dialogue.
    await input.setInputFiles([photo('three.png')]);
    const sentAgain = page.waitForResponse(r => r.url().includes(`/conversations/${convId}/`) && r.request().method() === 'POST');
    await page.getByRole('button', { name: 'Надіслати' }).click();
    const second = await (await sentAgain).json();
    const last = page.getByRole('log').getByRole('link').filter({ has: page.locator(`img[src$="${second.images[0].thumbnail_url}"]`) });
    await last.click();
    const viewer = page.getByRole('dialog', { name: 'Фото з листування на весь екран' });
    const shown = (path: string) => viewer.locator(`img[src$="${path}"]`);
    await expect(shown(second.images[0].url)).toBeInViewport();
    await expect.poll(() => shown(second.images[0].url).evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
    await viewer.getByRole('button', { name: 'Попереднє фото' }).click();
    await expect(shown(url)).toBeInViewport();
    await viewer.getByRole('button', { name: 'Закрити' }).click();
    await expect(viewer).toHaveCount(0);
    await expect(last).toBeFocused();
    expect(buyerCtx.pages()).toHaveLength(1);
    await buyerCtx.close();
  });
});

test.describe('Confirmation of a payment (9.14)', () => {
  let paymentsOn = false;

  test.beforeAll(async ({ request }) => {
    const config = await request.get('/api/v1/payments/config/');
    paymentsOn = config.ok() && (await config.json()).enabled;
  });

  test.use({ storageState: storageStatePath('buyer') });

  test('a completed payment has a printable page, others do not', async ({ page, api }) => {
    test.skip(!paymentsOn, 'PAYMENTS_ENABLED=false on this stack');
    await page.goto('/me/payments');
    await page.getByRole('link', { name: 'Підтвердження платежу E2E-PAY-OK' }).click();
    await expect(page.getByRole('heading', { name: 'Підтвердження оплати' })).toBeVisible();
    await expect(page.getByText('Це не фіскальний чек')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Надрукувати' })).toBeVisible();

    await page.goto('/me/payments/E2E-PAY-FOREIGN');
    await expect(page.getByText('Підтвердження немає')).toBeVisible();

    const buyer = await api('buyer');
    expect((await buyer.get('/api/v1/payments/E2E-PAY-PENDING/receipt/')).status()).toBe(404);
  });

  test('9.17: a failed payment can be repeated, a pending one cannot', async ({ page }) => {
    test.skip(!paymentsOn, 'PAYMENTS_ENABLED=false on this stack');
    const row = (order_id: string, status: string, status_label: string, title: string) => ({
      order_id, status, status_label, created_at: '2026-12-01T10:00:00Z', purpose: 'local_listing_promote',
      purpose_label: 'Просування оголошення', description: '', amount: '79.00', currency: 'UAH', tariff: 'ТОП',
      can_repeat: status === 'failed', local_listing_id: 1, local_listing_title: title,
    });
    await page.route('**/api/v1/payments/mine/**', (route) => route.fulfill({
      json: {
        count: 2, next: null, previous: null,
        results: [row('p-1', 'failed', 'Не оплачено', 'Audi A4 2018'), row('p-2', 'pending', 'Очікує', 'Mazda 6 2019')],
      },
    }));
    await page.goto('/me/payments');
    const rows = page.getByTestId('payment-row');
    await expect(rows).toHaveCount(2);
    await expect(rows.filter({ hasText: 'Mazda 6 2019' }).getByRole('button')).toHaveCount(0);
    await rows.filter({ hasText: 'Не оплачено' }).getByRole('button', { name: 'Оплатити ще раз просування Audi A4 2018' }).click();
    await expect(page.getByRole('dialog', { name: 'Просування оголошення' }).getByText('Audi A4 2018')).toBeVisible();
  });
});
