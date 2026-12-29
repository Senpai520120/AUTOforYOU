/**
 * E2E: trust (task 10.8) - partner and contact next to the form, the screen after the lead with the term and
 * steps,
 * «About us», hiding links to empty sections.
 *
 * Client components take settings from /api/v1/site-settings/ - they are substituted via page.route.
 * Server rendering (footer, /about, /prigon) is cached for 60 s and page.route does not intercept it,
 * so there we check the seed state, and the empty state - by Django tests and test.fixme.
 */
import type { Page, Request } from '@playwright/test';
import { test, expect } from './fixtures';
import { fillCalcForm } from './helpers/calc-form';
import { ONE_LOOK, PAGE_CACHE } from './helpers/timeouts';

const API = process.env.E2E_API_URL ?? 'http://localhost';
const LEADS_URL = (r: Request) => r.url().endsWith('/api/v1/leads/') && r.method() === 'POST';

test.use({ storageState: { cookies: [], origins: [] } });

type Patch = Record<string, unknown>;

async function patchSettings(page: Page, patch: Patch) {
  await page.route('**/api/v1/site-settings/', async (r) => {
    const real = await (await r.fetch()).json();
    await r.fulfill({ json: { ...real, ...patch } });
  });
}

async function calculate(page: Page) {
  await page.goto('/calculator');
  await fillCalcForm(page);
  await page.getByRole('button', { name: 'Розрахувати' }).click();
  await expect(page.getByRole('heading', { name: 'Залишити заявку брокеру' })).toBeVisible();
}

async function submitLead(page: Page) {
  const form = page.getByTestId('lead-form');
  await form.getByLabel("Ім'я").fill('[E2E] Довіра');
  await form.getByLabel('Телефон').fill('067 123 45 67');
  await form.getByLabel(/обробку персональних даних/).check();
  await form.getByLabel(/передачу моїх контактних даних партнеру/).check();
  const [resp] = await Promise.all([
    page.waitForResponse((r) => LEADS_URL(r.request())),
    form.getByRole('button', { name: 'Надіслати' }).click(),
  ]);
  expect(resp.status()).toBe(201);
}

test.describe('Partner and contact next to the form', () => {
  test('success: the partner name and phone next to the button', async ({ page }) => {
    await patchSettings(page, { partner_name: '[E2E] Партнер', phone: '+380500000000' });
    await calculate(page);
    const info = page.getByTestId('lead-partner-info');
    await expect(info).toContainText('Заявку обробляє партнер: [E2E] Партнер');
    await expect(info).toContainText('+380500000000');
  });

  test('bypass: without a partner there is no block, the dead end «недоступні» stays in place', async ({ page }) => {
    await patchSettings(page, { partner_name: '', partner_consent_text: '' });
    await calculate(page);
    await expect(page.getByText('Заявки онлайн тимчасово недоступні')).toBeVisible();
    await expect(page.getByTestId('lead-partner-info')).toHaveCount(0);
  });
});

test.describe('Screen after the lead', () => {
  test('success: term and steps from the settings, HTML in a step is shown as text', async ({ page }) => {
    await patchSettings(page, {
      lead_response_hours: 4,
      lead_next_steps: '[E2E] Перший крок\n\n[E2E] <b>Другий</b> крок',
    });
    await calculate(page);
    await submitLead(page);
    const success = page.getByTestId('lead-success');
    await expect(success).toContainText('Ми відповімо протягом 4 год');
    const steps = page.getByTestId('lead-next-steps').getByRole('listitem');
    await expect(steps).toHaveCount(2);
    await expect(steps.nth(0)).toHaveText('[E2E] Перший крок');
    await expect(steps.nth(1)).toHaveText('[E2E] <b>Другий</b> крок');
  });

  test('bypass: without term and steps there are none, the old phrase remains', async ({ page }) => {
    await patchSettings(page, { lead_response_hours: null, lead_next_steps: '' });
    await calculate(page);
    await submitLead(page);
    const success = page.getByTestId('lead-success');
    await expect(success).toContainText("Брокер зв'яжеться з вами найближчим часом");
    await expect(success).not.toContainText('Ми відповімо протягом');
    await expect(page.getByTestId('lead-next-steps')).toHaveCount(0);
  });
});

test.describe('About us', () => {
  async function aboutText(request: import('@playwright/test').APIRequestContext): Promise<string> {
    const data = await (await request.get(`${API}/api/v1/site-settings/`)).json();
    return (data.about_text ?? '').trim();
  }

  test('success: text from the seed and a link in the footer', async ({ page, request }) => {
    test.skip(!(await aboutText(request)), 'about_text порожній (стек без e2e_seed)');
    test.setTimeout(120_000);
    // The page and the footer are cached for 60 s: if they were opened before the seed, we reload.
    await expect(async () => {
      await page.goto('/about');
      await expect(page.getByTestId('about-text')).toContainText('[E2E]', ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await expect(page.locator('footer').getByRole('link', { name: 'Про нас' })).toBeVisible();
  });

  test('bypass: empty text - 404 and no link in the footer', async ({ page, request }) => {
    test.fixme(!!(await aboutText(request)), 'TRUST-1 → 10.8: порожній стан недосяжний на сидованому стеку (покрито Django-тестами)');
    const res = await page.goto('/about');
    expect(res?.status()).toBe(404);
    await expect(page.locator('footer').getByRole('link', { name: 'Про нас' })).toHaveCount(0);
  });
});

test.describe('Hiding links to an empty section', () => {
  async function published(request: import('@playwright/test').APIRequestContext): Promise<boolean> {
    const data = await (await request.get(`${API}/api/v1/content/how-it-works/`)).json();
    return data.published === true;
  }

  test('calculator: the link «Як працює пригон» depends on the API state', async ({ page, request }) => {
    const on = await published(request);
    await page.goto('/calculator');
    const link = page.getByTestId('calc-link-how-it-works');
    if (on) await expect(link).toBeVisible();
    else {
      await expect(page.getByTestId('calculator-how-we-count')).toBeVisible();
      await expect(link).toHaveCount(0);
    }
  });

  test('bypass: an empty section - /how-it-works still 200 with how-it-works-empty', async ({ page, request }) => {
    test.fixme(await published(request), 'TRUST-1 → 10.8: на сидованому стеку розділ опубліковано, порожній стан недосяжний');
    const res = await page.goto('/how-it-works');
    expect(res?.status()).toBe(200);
    await expect(page.getByTestId('how-it-works-empty')).toBeVisible();
  });
});
