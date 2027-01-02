/**
 * E2E: broker's cabinet (task 2.4, 23-P24). Data from e2e_seed: a client request from buyer with UTM tiktok
 * and a guest request with a harmful utm_campaign. Tests run in sequence: the client sees the status after
 * the broker.
 */
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

test.describe.configure({ mode: 'serial' });

const CLIENT_LEAD = '[E2E] Клієнт брокера';
const XSS_LEAD = '[E2E] Гість XSS';

const row = (page: Page, name: string) => page.getByTestId('broker-lead-item').filter({ hasText: name });

// The list is paginated, and other specs create requests: we look for the seeded request by its unique name,
// not on the first page.
async function searchLeads(page: Page, text: string) {
  await page.getByLabel('Ім’я, телефон або номер заявки').fill(text);
  await page.getByRole('button', { name: 'Знайти' }).click();
}

async function openXssLead(page: Page) {
  await page.goto('/broker/leads');
  await page.getByLabel('Ім’я, телефон або номер заявки').fill('Гість XSS');
  await page.getByRole('button', { name: 'Знайти' }).click();
  await expect(page).not.toHaveURL(/search=/);
  await row(page, XSS_LEAD).getByRole('link').click();
  await expect(page).toHaveURL(/\/broker\/leads\/\d+/);
}

test.describe('Broker', () => {
  test.use({ storageState: storageStatePath('broker') });

  test('list: source tiktok, filter by source, card, «Взяти в роботу» and «Договір»', async ({ page }) => {
    await page.goto('/broker/leads');
    await expect(page.getByRole('heading', { name: 'Заявки', exact: true })).toBeVisible();
    await searchLeads(page, 'Клієнт брокера');
    await expect(row(page, CLIENT_LEAD)).toBeVisible();
    await expect(row(page, CLIENT_LEAD).getByTestId('lead-utm-source')).toHaveText('tiktok');
    await expect(page.getByTestId('new-count')).toBeVisible();

    // The source filter keeps this request and removes the others.
    await page.goto('/broker/leads?utm_source=tiktok');
    await searchLeads(page, 'Клієнт брокера');
    await expect(row(page, CLIENT_LEAD)).toBeVisible();
    await searchLeads(page, 'Гість XSS');
    await expect(page.getByText('Заявок за цими умовами немає')).toBeVisible();
    await expect(row(page, XSS_LEAD)).toHaveCount(0);

    await searchLeads(page, 'Клієнт брокера');
    await row(page, CLIENT_LEAD).getByRole('link').click();
    await expect(page.getByRole('heading', { name: /AFY-\d{4}-\d+/ })).toBeVisible();
    await expect(page.getByTestId('lead-status')).toHaveText('Нова');
    // Source and contact method.
    await expect(page.getByTestId('lead-source-block')).toContainText('Точка входу');
    await expect(page.getByTestId('utm-source')).toHaveText('tiktok');
    await expect(page.getByTestId('utm-campaign')).toHaveText('spring');
    await expect(page.getByText('Спосіб зв’язку:')).toContainText('Telegram');
    await expect(page.getByRole('link', { name: '@e2e_client' })).toHaveAttribute('href', 'https://t.me/e2e_client');
    await expect(page.getByRole('link', { name: '+380671234567' })).toHaveAttribute('href', 'tel:+380671234567');
    await expect(page.getByTestId('first-response')).toContainText('ще немає');

    await page.getByRole('button', { name: 'Взяти в роботу' }).click();
    await expect(page.getByTestId('lead-status')).toHaveText('У роботі');
    await expect(page.getByTestId('first-response')).toContainText('через');

    await page.getByRole('button', { name: 'Договір', exact: true }).click();
    await expect(page.getByTestId('lead-status')).toHaveText('Договір');
    // Log: creation + two changes.
    await expect(page.getByTestId('history-item')).toHaveCount(3);
    await expect(page.getByTestId('lead-history')).toContainText('Брокер #');
  });

  test('400 error when changing status: clear message, status did not change', async ({ page }) => {
    await openXssLead(page);
    await expect(page.getByTestId('lead-status')).toHaveText('Нова');
    await page.route('**/api/v1/broker/leads/*/status/', (route) =>
      route.fulfill({
        status: 400, contentType: 'application/json',
        body: JSON.stringify({ detail: 'Перехід new -> rejected неприпустимий' }),
      }));
    await page.getByRole('button', { name: 'Відмова', exact: true }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Так, відмова' }).click();
    await expect(page.getByText('Перехід new -> rejected неприпустимий')).toBeVisible();
    await expect(page.getByTestId('lead-status')).toHaveText('Нова');
  });

  test('«Спам» requires confirmation: «Скасувати» does not send a request', async ({ page }) => {
    await openXssLead(page);
    await expectNoRequest(page, (r) => r.url().includes('/status/'), async () => {
      await page.getByRole('button', { name: 'Спам', exact: true }).click();
      await page.getByRole('dialog').getByRole('button', { name: 'Скасувати' }).click();
    });
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByTestId('lead-status')).toHaveText('Нова');
  });

  test('a page beyond the list opens the first one', async ({ page }) => {
    await page.goto('/broker/leads?page=999');
    await expect(page).not.toHaveURL(/page=/);
    await expect(page.getByTestId('broker-lead-item').first()).toBeVisible();
  });

  test('harmful utm_campaign is shown as text: no dialogs and no script execution', async ({ page }) => {
    const dialogs: string[] = [];
    page.on('dialog', (d) => { dialogs.push(d.message()); void d.dismiss(); });
    await openXssLead(page);
    await expect(page.getByTestId('utm-campaign')).toHaveText('<script>window.__xss=1</script>');
    expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
    expect(dialogs).toHaveLength(0);
    // <img onerror> in a comment is also text: there is no element, the handler did not fire.
    await expect(page.getByText('<img src=x onerror=window.__xss=2>')).toBeVisible();
    await expect(page.locator('img[src="x"]')).toHaveCount(0);
    expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
    // The source value is not a link.
    await expect(page.getByTestId('lead-source-block').getByRole('link')).toHaveCount(0);
  });

  test('the panel of the cabinet leads to the requests of clients', async ({ page, header }) => {
    await page.goto('/me');
    const menu = await header.openAccountMenu();
    await expect(menu.getByRole('link', { name: 'Заявки', exact: true })).toHaveAttribute('href', '/broker/leads');
  });
});

test.describe('Client (buyer)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('sees the new status of their request in /me/leads', async ({ page }) => {
    await page.goto('/me/leads');
    const item = page.getByTestId('lead-item').filter({ hasText: 'Toyota RAV4' });
    await expect(item.first()).toContainText('Договір');
  });

  test('menu without «Заявки» and «Оптові лоти»; /broker/leads → «Доступ обмежено», API 403', async ({ page, api, header }) => {
    await page.goto('/me');
    await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toBeVisible();
    await expect(page.getByText('Покупець', { exact: true })).toHaveCount(0);
    const menu = await header.openAccountMenu();
    await expect(menu.getByRole('link', { name: 'Кабінет', exact: true })).toBeVisible();
    await expect(menu.getByRole('link', { name: 'Заявки', exact: true })).toHaveCount(0);
    await expect(menu.getByRole('link', { name: 'Оптові лоти' })).toHaveCount(0);

    const [resp] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/v1/broker/leads/')),
      page.goto('/broker/leads'),
    ]);
    expect(resp.status()).toBe(403);
    await expect(page.getByRole('heading', { name: 'Доступ обмежено' })).toBeVisible();
    await expect(page.getByTestId('broker-lead-item')).toHaveCount(0);

    const buyerApi = await api('buyer');
    const filtered = await buyerApi.get('/api/v1/broker/leads/?utm_source=tiktok');
    expect(filtered.status()).toBe(403);
  });
});

test.describe('Guest', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('/broker/leads -> /login', async ({ page }) => {
    await page.goto('/broker/leads');
    await expect(page).toHaveURL(/\/login/);
  });
});

test.describe('Mobile @mobile', () => {
  test.use({ storageState: storageStatePath('broker') });

  test('/broker/leads on a narrow screen without horizontal scroll @mobile', async ({ page }) => {
    await page.goto('/broker/leads');
    // Pagination: other specs (lead, lead-duplicates, trust) create requests and push the seeded one off the
    // first page.
    await searchLeads(page, 'Клієнт брокера');
    await expect(row(page, CLIENT_LEAD)).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
