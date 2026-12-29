/**
 * E2E: «How the import works» and FAQ (task 2.13).
 *
 * /how-it-works and the footer are rendered on the Next server and cached for 60 s, page.route does not
 * intercept them.
 * The e2e_seed creates active records «[E2E] …» (drafts from the migration stay inactive), so on the seeded
 * stack
 * we check the filled state, and the empty one - only when there is no content (otherwise test.skip).
 * The FAQ block under the calculator is client-side: it is emulated via page.route.
 */
import { test, expect } from './fixtures';
import { ONE_LOOK, PAGE_CACHE } from './helpers/timeouts';

const API = process.env.E2E_API_URL ?? 'http://localhost';
const FAQ_URL = '**/api/v1/content/faq/**';

test.use({ storageState: { cookies: [], origins: [] } });

async function isPublished(request: import('@playwright/test').APIRequestContext): Promise<boolean> {
  const data = await (await request.get(`${API}/api/v1/content/how-it-works/`)).json();
  return data.published === true;
}

test.describe('«Як працює пригон» page', () => {
  test('success: steps in order, the FAQ expands, link to the calculator and in the footer', async ({ page, request }) => {
    test.skip(!(await isPublished(request)), 'немає опублікованого контенту (стек без e2e_seed)');
    test.setTimeout(120_000);
    // The page and the footer are cached for 60 s: if they were opened before e2e_seed, we reload until it
    // updates.
    await expect(async () => {
      await page.goto('/how-it-works');
      await expect(page.getByTestId('import-step').first()).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);

    const steps = page.getByTestId('import-step');
    await expect(steps).toHaveCount(3);
    await expect(steps.nth(0)).toContainText('[E2E] Етап перший');
    await expect(steps.nth(1)).toContainText('[E2E] Етап другий');
    await expect(steps.nth(2)).toContainText('[E2E] Етап третій');

    const item = page.getByTestId('faq-block').getByTestId('faq-item').first();
    await item.getByText('[E2E] Питання для сторінки?').click();
    await expect(item).toContainText('[E2E] Відповідь 1');

    expect(await page.content()).not.toContain('ПЕРЕВІРИТИ');
    await expect(page.getByRole('link', { name: 'Розрахувати вартість' })).toHaveAttribute('href', '/calculator');

    await expect(async () => {
      await page.goto('/how-it-works');
      await expect(page.locator('footer').getByRole('link', { name: 'Як працює пригон' })).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await page.locator('footer').getByRole('link', { name: 'Як працює пригон' }).click();
    await expect(page).toHaveURL(/\/how-it-works$/);
  });

  test("bypass: without published records - 200, «Інформація скоро з'явиться», no marks, noindex", async ({ page, request }) => {
    test.skip(await isPublished(request), 'на стеку є опублікований контент (сид e2e): порожній стан недосяжний');
    const res = await page.goto('/how-it-works');
    expect(res?.status()).toBe(200);
    await expect(page.getByTestId('how-it-works-empty')).toContainText("Інформація скоро з'явиться");
    await expect(page.getByTestId('import-step')).toHaveCount(0);
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', /noindex/);
    expect(await page.content()).not.toContain('ПЕРЕВІРИТИ');
    await expect(page.locator('footer').getByRole('link', { name: 'Як працює пригон' })).toHaveCount(0);
  });
});

test.describe('FAQ under the calculator', () => {
  test('success: a record with a flag is shown and expands', async ({ page }) => {
    await page.route(FAQ_URL, route =>
      route.fulfill({ json: { faq: [{ question: 'Тестове питання?', answer: 'Рядок 1\nРядок 2' }] } }));
    await page.goto('/calculator');
    const block = page.getByTestId('calculator-faq');
    await expect(block).toBeVisible();
    const item = block.getByTestId('faq-item').first();
    await item.getByText('Тестове питання?').click();
    await expect(item).toContainText('Рядок 2');
  });

  test('success: without interception the question from the seed for the calculator is shown', async ({ page, request }) => {
    const data = await (await request.get(`${API}/api/v1/content/faq/?place=calculator`)).json();
    test.skip(data.faq.length === 0, 'немає FAQ для калькулятора (стек без e2e_seed)');
    await page.goto('/calculator');
    await expect(page.getByTestId('calculator-faq')).toContainText('[E2E] Питання для калькулятора?');
    await expect(page.getByTestId('calculator-faq')).not.toContainText('[E2E] Питання для сторінки?');
  });

  test('bypass: an empty list - the block is not shown', async ({ page }) => {
    await page.route(FAQ_URL, route => route.fulfill({ json: { faq: [] } }));
    await page.goto('/calculator');
    await expect(page.getByRole('heading', { name: 'Калькулятор вартості «під ключ»' })).toBeVisible();
    await expect(page.getByTestId('calculator-faq')).toHaveCount(0);
  });

  test('error: API 500 - the calculator page works, no block', async ({ page }) => {
    await page.route(FAQ_URL, route => route.fulfill({ status: 500, json: { detail: 'x' } }));
    await page.goto('/calculator');
    await expect(page.getByRole('heading', { name: 'Калькулятор вартості «під ключ»' })).toBeVisible();
    await expect(page.getByTestId('calculator-faq')).toHaveCount(0);
  });

  test('bypass: <script> in the response is shown as text and is not executed', async ({ page }) => {
    let executed = false;
    await page.exposeFunction('__xss', () => { executed = true; });
    await page.route(FAQ_URL, route =>
      route.fulfill({ json: { faq: [{ question: 'Q', answer: '<script>window.__xss()</script><img src=x onerror="window.__xss()">' }] } }));
    await page.goto('/calculator');
    const item = page.getByTestId('calculator-faq').getByTestId('faq-item');
    await item.getByText('Q', { exact: true }).click();
    await expect(item).toContainText('<script>window.__xss()</script>');
    expect(executed).toBe(false);
  });
});

test.describe('13.10: «Контакти» page', () => {
  test('success and bypass: only the filled public fields; the form is always there', async ({ page, request }) => {
    const s = await (await request.get(`${API}/api/v1/site-settings/`)).json();
    const filled = [s.phone, s.support_email, s.privacy_email].filter(Boolean) as string[];
    const res = await page.goto('/contacts');
    expect(res?.status()).toBe(200);
    await expect(page.getByTestId('feedback-form')).toBeVisible();
    const block = page.getByTestId('contacts');
    for (const value of filled) await expect(block).toContainText(value);
    // Only filled fields get a row.
    await expect(block.getByText('Телефон', { exact: true })).toHaveCount(s.phone ? 1 : 0);
    await expect(block.getByText('ЄДРПОУ / РНОКПП')).toHaveCount(s.owner_code ? 1 : 0);
  });
});
