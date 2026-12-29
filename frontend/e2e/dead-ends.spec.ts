/**
 * E2E: dead ends before a request (task 10.7): fallback contact from SiteSettings and «Спробувати ще раз».
 * Failures are replaced via page.route; contacts are taken from the response, not from hardcode.
 */
import type { Page, Request } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { fillCalcForm } from './helpers/calc-form';

const SETTINGS = '**/api/v1/site-settings/';
const RATES = '**/api/v1/pricing/rates/';
const PHONE = '+380501112233';
const NO_CONTACTS = {
  phone: '', manager_contact: '', support_email: '', telegram_channel_url: '', telegram_bot_username: '',
};
const isSettings = (r: Request) => r.url().endsWith('/api/v1/site-settings/');

async function patchSettings(page: Page, patch: Record<string, unknown>) {
  await page.route(SETTINGS, async (r) => {
    const real = await (await r.fetch()).json();
    await r.fulfill({ json: { ...real, ...patch } });
  });
}

async function unconfigured(page: Page) {
  await page.route(RATES, async (r) => {
    const b = await (await r.fetch()).json();
    await r.fulfill({ json: { ...b, options: { ...b.options, is_configured: false, auctions: [] } } });
  });
}

async function openLeadForm(page: Page) {
  await page.goto('/calculator');
  await fillCalcForm(page);
  await page.getByRole('button', { name: 'Розрахувати' }).click();
  await expect(page.getByRole('heading', { name: 'Залишити заявку брокеру' })).toBeVisible();
}

test.describe('Request form without partner', () => {
  test('contact is visible instead of the fields', async ({ page }) => {
    await patchSettings(page, { partner_name: '', partner_consent_text: '', phone: PHONE });
    await openLeadForm(page);
    await expect(page.getByText('Заявки онлайн тимчасово недоступні')).toBeVisible();
    await expect(page.getByTestId('fallback-contact').getByRole('link', { name: PHONE }))
      .toHaveAttribute('href', `tel:${PHONE}`);
    await expect(page.getByLabel(/Згода на передачу контактів партнеру/)).toHaveCount(0);
  });

  test('settings loaded on the second try: form without reload', async ({ page }) => {
    let calls = 0;
    let broken = true;
    await page.route(SETTINGS, async (r) => {
      calls += 1;
      if (broken) await r.fulfill({ status: 503, json: { detail: 'down' } });
      else await r.continue();
    });
    await openLeadForm(page);
    await expect(page.getByText('Заявки онлайн тимчасово недоступні')).toBeVisible();
    const form = page.getByTestId('lead-form');

    broken = false;
    const before = calls;
    await page.getByRole('button', { name: 'Спробувати ще раз' }).click();
    await expect(page.getByText('Заявки онлайн тимчасово недоступні')).toHaveCount(0);
    expect(calls - before).toBe(1);
    await expect(form.getByLabel(/передачу моїх контактних даних партнеру/)).toBeEnabled();
  });

  test('no contacts: honest text, no tel/mailto and no button that would not help', async ({ page }) => {
    await patchSettings(page, { partner_name: '', partner_consent_text: '', ...NO_CONTACTS });
    await openLeadForm(page);
    const box = page.getByTestId('lead-unavailable');
    await expect(box.getByTestId('fallback-no-contact'))
      .toHaveText('Зараз ми не можемо прийняти заявку онлайн. Спробуйте ще раз трохи пізніше.');
    await expect(box.locator('a[href^="tel:"], a[href^="mailto:"]')).toHaveCount(0);
    await expect(box.getByRole('button', { name: 'Спробувати ще раз' })).toHaveCount(0);
  });

  test('settings not loaded (503): the same state without a contact', async ({ page }) => {
    await page.route(SETTINGS, (r) => r.fulfill({ status: 503, json: { detail: 'down' } }));
    await openLeadForm(page);
    await expect(page.getByTestId('fallback-no-contact')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Спробувати ще раз' })).toBeVisible();
  });

  test('during retry the button is blocked and there is no second request', async ({ page }) => {
    let calls = 0;
    await page.route(SETTINGS, async (r) => {
      calls += 1;
      if (calls > 1) await new Promise((res) => setTimeout(res, 1500));
      await r.fulfill({ status: 503, json: { detail: 'down' } });
    });
    await openLeadForm(page);
    // There are 4 more components on the page (cookie banner, analytics, carVertical, header) that read the same
    // settings
    // on mount; we count only the requests that appeared AFTER the click on retry.
    await page.waitForLoadState('networkidle');
    const afterLoad = calls;
    await page.getByRole('button', { name: 'Спробувати ще раз' }).click();
    const busy = page.getByRole('button', { name: 'Завантажую…' });
    await expect(busy).toBeDisabled();
    await expectNoRequest(page, isSettings, async () => {
      await busy.click({ force: true }).catch(() => {});
    }, 500);
    await expect(page.getByRole('button', { name: 'Спробувати ще раз' })).toBeEnabled();
    expect(calls - afterLoad).toBe(1);
  });
});

test.describe('One settings request (10.16)', () => {
  test('/calculator: exactly one site-settings request on load', async ({ page }) => {
    const hits: string[] = [];
    page.on('request', (r) => { if (isSettings(r)) hits.push(r.url()); });
    await page.goto('/calculator');
    await expect(page.getByRole('button', { name: 'Розрахувати' })).toBeVisible();
    await page.waitForLoadState('networkidle');
    expect(hits).toHaveLength(1);
  });
});

test.describe('Calculator', () => {
  test('reference data did not load: contact, retry shows the form', async ({ page }) => {
    let broken = true;
    await page.route(RATES, (r) => (broken ? r.abort() : r.continue()));
    await patchSettings(page, { phone: PHONE });
    await page.goto('/calculator');
    await expect(page.getByText('Не вдалося завантажити калькулятор')).toBeVisible();
    await expect(page.getByTestId('fallback-contact').getByRole('link', { name: PHONE })).toBeVisible();
    broken = false;
    await page.getByRole('button', { name: 'Спробувати ще раз' }).click();
    await expect(page.getByRole('button', { name: 'Розрахувати' })).toBeVisible();
  });

  test('not configured: contact and button, no form', async ({ page }) => {
    await unconfigured(page);
    await patchSettings(page, { phone: PHONE });
    await page.goto('/calculator');
    await expect(page.getByTestId('calc-not-configured')).toContainText('Калькулятор ще не налаштовано');
    await expect(page.getByTestId('fallback-contact')).toContainText(PHONE);
    await expect(page.getByRole('button', { name: 'Спробувати ще раз' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Розрахувати' })).toHaveCount(0);
  });

  test('not configured and no contacts: honest text', async ({ page }) => {
    await unconfigured(page);
    await patchSettings(page, NO_CONTACTS);
    await page.goto('/calculator');
    await expect(page.getByTestId('fallback-no-contact')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Спробувати ще раз' })).toBeVisible();
  });

  test('calculation validation (400): no fallback contact', async ({ page }) => {
    await page.route('**/api/v1/pricing/calculate/', (r) =>
      r.fulfill({ status: 400, json: { auction_price_usd: ['Некоректна ціна.'] } }));
    await patchSettings(page, { phone: PHONE });
    await page.goto('/calculator');
    await fillCalcForm(page);
    await page.getByRole('button', { name: 'Розрахувати' }).click();
    await expect(page.getByTestId('calc-error')).toBeVisible();
    await expect(page.getByTestId('fallback-contact')).toHaveCount(0);
  });

  test('calculation failure (503): contact under the error', async ({ page }) => {
    await page.route('**/api/v1/pricing/calculate/', (r) => r.fulfill({ status: 503, json: {} }));
    await patchSettings(page, { phone: PHONE });
    await page.goto('/calculator');
    await fillCalcForm(page);
    await page.getByRole('button', { name: 'Розрахувати' }).click();
    await expect(page.getByTestId('calc-error').getByTestId('fallback-contact')).toContainText(PHONE);
  });
});
