/**
 * E2E: lead journal and attribution (task 2.15): AFY code, partner consent, qualification,
 * partner status, CSV without PII, deletion forbidden, CSV access by role.
 */
import fs from 'fs';
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath, answerCookieBanner } from './fixtures';
import { fillCalcForm } from './helpers/calc-form';

const PHONE_DIGITS = '671234567';
const NAME = '[E2E] Журнал';

async function startForm(page: Page) {
  await page.goto('/calculator');
  await fillCalcForm(page);
  await page.getByRole('button', { name: 'Розрахувати' }).click();
  await expect(page.getByRole('heading', { name: 'Залишити заявку брокеру' })).toBeVisible();
  return page.getByTestId('lead-form');
}

test.describe('Guest and broker', () => {
  test('no partner consent: button blocked; with consent the code is shown, broker qualifies and downloads CSV', async ({ page, browser }) => {
    const form = await startForm(page);
    await form.getByLabel("Ім'я").fill(NAME);
    await form.getByLabel('Телефон').fill('067 123 45 67');
    await form.getByLabel(/обробку персональних даних/).check();
    const submit = form.getByRole('button', { name: 'Надіслати' });
    await expect(submit).toBeDisabled();
    await form.getByLabel(/передачу моїх контактних даних партнеру/).check();
    await expect(submit).toBeEnabled();
    await submit.click();
    const success = page.getByTestId('lead-success');
    await expect(success).toContainText(/AFY-\d{4}-\d+/);
    const code = (await success.innerText()).match(/AFY-\d{4}-\d+/)![0];

    const ctx = await browser.newContext({ storageState: storageStatePath('broker') });
    const broker = await ctx.newPage();
    await answerCookieBanner(broker);
    await broker.goto('/broker/leads');
    await broker.getByLabel('Ім’я, телефон або номер заявки').fill(NAME);
    await broker.getByRole('button', { name: 'Знайти' }).click();
    await broker.getByTestId('broker-lead-item').filter({ hasText: code }).getByRole('link').click();
    await expect(broker.getByRole('heading', { name: code })).toBeVisible();
    await expect(broker.getByTestId('lead-qualification')).toHaveText('Не оцінено');

    for (const question of ['Бюджет не нижче порога', 'Термін не більше 3 місяців', 'Знає про ремонт']) {
      const radio = broker.getByRole('radio', { name: new RegExp(`Так — ${question}`) });
      await radio.click();
      await expect(radio).toBeChecked();
    }
    const no = broker.getByRole('radio', { name: /Ні — Готовий до депозиту/ });
    await no.click();
    await expect(no).toBeChecked();
    await expect(broker.getByTestId('lead-qualification')).toHaveText('Гаряча');

    await broker.getByLabel('Статус за словами партнера').selectOption('deposit');
    await expect(broker.getByLabel('Статус за словами партнера')).toHaveValue('deposit');

    await broker.goto('/broker/leads');
    await expect(broker.getByTestId('export-note')).toHaveCount(0);
    await broker.getByRole('button', { name: 'Мої', exact: true }).click();
    await expect(broker.getByTestId('export-note')).toBeVisible();
    const [download] = await Promise.all([
      broker.waitForEvent('download'),
      broker.getByRole('button', { name: 'Завантажити CSV: усі заявки' }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^leads-.*\.csv$/);
    const text = fs.readFileSync((await download.path())!, 'utf-8');
    expect(text).toContain(code);
    expect(text).not.toContain(PHONE_DIGITS);
    expect(text).not.toContain(NAME);
    await ctx.close();
  });
});

test.describe('Bypass and rights', () => {
  test('the broker cannot delete a lead via the API (405)', async ({ api }) => {
    const broker = await api('broker');
    const list = await broker.get('/api/v1/broker/leads/');
    expect(list.status()).toBe(200);
    const results = (await list.json()).results as { id: number }[];
    test.skip(results.length === 0, 'немає заявок для перевірки');
    const resp = await broker.delete(`/api/v1/broker/leads/${results[0].id}/`);
    expect(resp.status()).toBe(405);
  });

  test('CSV: a client without the role gets 403, anonymous 401, broker 200', async ({ api, request }) => {
    const path = '/api/v1/broker/leads/export.csv';
    expect((await request.get(path)).status()).toBe(401);
    expect((await (await api('buyer')).get(path)).status()).toBe(403);
    const ok = await (await api('broker')).get(path);
    expect(ok.status()).toBe(200);
    expect(ok.headers()['content-type']).toContain('text/csv');
  });
});
