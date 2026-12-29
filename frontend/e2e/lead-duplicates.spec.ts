/**
 * E2E: protection against a duplicate lead (task 10.13): one POST on a double click, the same Idempotency-Key
 * on a retry after a dropped connection, 409 for a foreign key, the key is not burned when the form is
 * invalid.
 */
import type { Page, Request } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { fillCalcForm } from './helpers/calc-form';

const LEADS_URL = (r: Request) => r.url().endsWith('/api/v1/leads/') && r.method() === 'POST';

async function calculate(page: Page) {
  await page.goto('/calculator');
  await fillCalcForm(page);
  await page.getByRole('button', { name: 'Розрахувати' }).click();
  await expect(page.getByRole('heading', { name: 'Залишити заявку брокеру' })).toBeVisible();
}

async function fillLead(page: Page, phone: string) {
  const form = page.getByTestId('lead-form');
  await form.getByLabel("Ім'я").fill('[E2E] Дубль');
  await form.getByLabel('Телефон').fill(phone);
  await form.getByLabel(/обробку персональних даних/).check();
  await form.getByLabel(/передачу моїх контактних даних партнеру/).check();
}

const submitBtn = (page: Page) => page.getByTestId('lead-form').getByRole('button', { name: 'Надіслати' });
// A unique phone per run: otherwise a retry within 60 min would create a duplicate lead.
const uniquePhone = () => `+3805${String(Date.now()).slice(-8)}`;

test.describe('Protection against a duplicate lead', () => {
  test('double click and Enter twice give one POST and one success screen', async ({ page }) => {
    await calculate(page);
    await fillLead(page, uniquePhone());
    const posts: Request[] = [];
    page.on('request', (r) => { if (LEADS_URL(r)) posts.push(r); });
    await expect(submitBtn(page)).toBeEnabled();
    await submitBtn(page).dblclick();
    await expect(page.getByTestId('lead-success')).toContainText(/Заявку №AFY-\d{4}-\d+ отримано/);
    expect(posts).toHaveLength(1);
    expect(posts[0].headers()['idempotency-key']).toMatch(/^[0-9a-f-]{36}$/);
  });

  test('a retry after a dropped connection uses the same Idempotency-Key, one lead', async ({ page }) => {
    await calculate(page);
    await fillLead(page, uniquePhone());
    const keys: (string | undefined)[] = [];
    let first = true;
    await page.route('**/api/v1/leads/', async (route) => {
      if (route.request().method() !== 'POST') return route.fallback();
      keys.push(route.request().headers()['idempotency-key']);
      if (first) {
        first = false;
        return route.abort();
      }
      return route.continue();
    });
    await expect(submitBtn(page)).toBeEnabled();
    await submitBtn(page).click();
    await expect(page.getByText('Не вдалося надіслати заявку')).toBeVisible();
    await expect(submitBtn(page)).toBeEnabled();
    await submitBtn(page).click();
    await expect(page.getByTestId('lead-success')).toBeVisible();
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);
  });

  test('a lead fixed after a dropped connection is sent with a new Idempotency-Key', async ({ page }) => {
    await calculate(page);
    await fillLead(page, uniquePhone());
    const keys: (string | undefined)[] = [];
    await page.route('**/api/v1/leads/', async (route) => {
      if (route.request().method() !== 'POST') return route.fallback();
      keys.push(route.request().headers()['idempotency-key']);
      return keys.length === 1 ? route.abort() : route.continue();
    });
    await expect(submitBtn(page)).toBeEnabled();
    await submitBtn(page).click();
    await expect(page.getByText('Не вдалося надіслати заявку')).toBeVisible();
    await page.getByTestId('lead-form').getByLabel("Ім'я").fill('[E2E] Дубль виправлений');
    await expect(submitBtn(page)).toBeEnabled();
    await submitBtn(page).click();
    await expect(page.getByTestId('lead-success')).toBeVisible();
    expect(keys).toHaveLength(2);
    expect(keys[1]).not.toBe(keys[0]);
  });

  test('the same key with another phone gives 409, without the number of another lead', async ({ page, request }) => {
    await calculate(page);
    const phone = uniquePhone();
    await fillLead(page, phone);
    const [req] = await Promise.all([page.waitForRequest(LEADS_URL), submitBtn(page).click()]);
    const key = req.headers()['idempotency-key'];
    const created = await (await req.response())!.json();
    await expect(page.getByTestId('lead-success')).toBeVisible();

    const other = `+3806${String(Date.now()).slice(-8)}`;
    const resp = await request.post('/api/v1/leads/', {
      headers: { 'Idempotency-Key': key },
      data: {
        name: '[E2E] Чужий', phone: other, source: 'landing', consent: true, partner_consent: true,
      },
    });
    expect(resp.status()).toBe(409);
    const text = await resp.text();
    expect(text).toContain('Ця заявка вже надіслана з іншими даними');
    expect(text).not.toContain(created.public_id);
    expect(text).not.toContain(phone);
  });

  test('after «Новий розрахунок» the key is different', async ({ page }) => {
    await calculate(page);
    await fillLead(page, uniquePhone());
    const [first] = await Promise.all([page.waitForRequest(LEADS_URL), submitBtn(page).click()]);
    await expect(page.getByTestId('lead-success')).toBeVisible();
    await page.getByRole('button', { name: 'Новий розрахунок' }).click();
    await calculate(page);
    await fillLead(page, uniquePhone());
    const [second] = await Promise.all([page.waitForRequest(LEADS_URL), submitBtn(page).click()]);
    expect(second.headers()['idempotency-key']).not.toBe(first.headers()['idempotency-key']);
  });

  test('empty phone: no request is sent', async ({ page }) => {
    await calculate(page);
    await fillLead(page, '');
    await expectNoRequest(page, LEADS_URL, async () => {
      await expect(submitBtn(page)).toBeEnabled();
      await submitBtn(page).click();
    });
    await expect(page.getByText('Вкажіть телефон.')).toBeVisible();
  });
});
