/**
 * E2E: funnel events without PII (task 10.15): lead_form_start - exactly one for the first input,
 * lead_submit_error - on a 500 response to the lead submission.
 */
import type { Page, Request } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { fillCalcForm } from './helpers/calc-form';

const isMetric = (key: string) => (r: Request) =>
  r.url().endsWith('/api/v1/metrics/event/') && r.method() === 'POST' && r.postData() === JSON.stringify({ key });

async function openForm(page: Page) {
  await page.goto('/calculator');
  await fillCalcForm(page);
  await page.getByRole('button', { name: 'Розрахувати' }).click();
  await expect(page.getByRole('heading', { name: 'Залишити заявку брокеру' })).toBeVisible();
}

test.describe('Lead funnel events', () => {
  test('the first input sends exactly one lead_form_start, the next ones send none', async ({ page }) => {
    await openForm(page);
    const starts: Request[] = [];
    page.on('request', (r) => { if (isMetric('lead_form_start')(r)) starts.push(r); });
    const form = page.getByTestId('lead-form');
    await form.getByLabel("Ім'я").fill('[E2E] Старт');
    await expect.poll(() => starts.length).toBe(1);
    await expectNoRequest(page, isMetric('lead_form_start'), async () => {
      await form.getByLabel('Телефон').fill('+380501112233');
    });
    expect(starts).toHaveLength(1);
  });

  test('a 500 response to the submission sends lead_submit_error', async ({ page }) => {
    await openForm(page);
    await page.route('**/api/v1/leads/', (route) =>
      route.request().method() === 'POST'
        ? route.fulfill({ status: 500, contentType: 'application/json', body: '{}' })
        : route.fallback());
    const errors: Request[] = [];
    page.on('request', (r) => { if (isMetric('lead_submit_error')(r)) errors.push(r); });
    const form = page.getByTestId('lead-form');
    await form.getByLabel("Ім'я").fill('[E2E] Помилка');
    await form.getByLabel('Телефон').fill('+380501112244');
    await form.getByLabel(/обробку персональних даних/).check();
    await form.getByLabel(/передачу моїх контактних даних партнеру/).check();
    const submit = form.getByRole('button', { name: 'Надіслати' });
    await expect(submit).toBeEnabled();
    await submit.click();
    await expect(page.getByText('Не вдалося надіслати заявку')).toBeVisible();
    await expect.poll(() => errors.length).toBe(1);
  });
});
