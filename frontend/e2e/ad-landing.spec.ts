/**
 * E2E: advertising pages /l/<slug> (task 9.30).
 *
 * Data: e2e_seed creates `e2e-ad` (linked to `e2e-toyota-camry`), `e2e-ad-no-price` and the draft
 * `e2e-ad-draft`. The sum is taken from the public API: the frontend calculates nothing.
 */
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import { ONE_LOOK, PAGE_CACHE } from './helpers/timeouts';

const API = process.env.E2E_API_URL ?? 'http://localhost';

test.use({ storageState: { cookies: [], origins: [] } });

/** The fetch is cached, so a page opened before the seed may stay 404 for a while. */
async function openAd(page: Page, path: string) {
  await expect(async () => {
    await page.goto(path);
    await expect(page.getByTestId('ad-benefits')).toBeVisible(ONE_LOOK);
  }).toPass(PAGE_CACHE);
}

test('lead from an ad keeps the source and utm; the page is noindex', async ({ page, request }) => {
  test.setTimeout(150_000);
  await openAd(page, '/l/e2e-ad?utm_source=meta&utm_campaign=e2e');
  const { price } = await (await request.get(`${API}/api/v1/landings/ad/e2e-ad/`)).json();

  await expect(page.getByRole('heading', { level: 1 })).toHaveText('[E2E] Рекламна сторінка');
  await expect(page.getByTestId('ad-benefits').getByRole('listitem')).toHaveCount(3);
  await expect(page.getByTestId('ad-estimate')).toHaveText('Орієнтовно');
  const shown = (await page.getByTestId('ad-total-usd').textContent()) ?? '';
  expect(Number(shown.replace(/\D/g, ''))).toBe(Math.round(Number(price.total_usd)));
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', /noindex/);

  const form = page.getByTestId('lead-form');
  await form.getByLabel("Ім'я").fill('[E2E] Реклама');
  await form.getByLabel('Телефон').fill('0671234567');
  await form.getByLabel(/обробку персональних даних/).check();
  await form.getByLabel(/передачу моїх контактних даних партнеру/).check();
  const sent = page.waitForRequest((r) => r.url().endsWith('/api/v1/leads/') && r.method() === 'POST');
  await form.getByRole('button', { name: 'Надіслати' }).click();
  const posted = await sent;
  expect(posted.postDataJSON()).toMatchObject({
    source: 'ad_landing', page_url: '/l/e2e-ad', utm: { source: 'meta', campaign: 'e2e' },
  });
  expect((await posted.response())?.status()).toBe(201);
});

test('without a link to a price model there is no price', async ({ page }) => {
  test.setTimeout(150_000);
  await openAd(page, '/l/e2e-ad-no-price');
  await expect(page.getByTestId('lead-form')).toBeVisible();
  await expect(page.getByTestId('ad-price')).toHaveCount(0);
});

test('draft and unknown slug — 404; the page is not in the sitemap', async ({ request }) => {
  for (const slug of ['e2e-ad-draft', 'e2e-ad-unknown']) {
    expect((await request.get(`/l/${slug}`)).status()).toBe(404);
  }
  expect(await (await request.get('/sitemap.xml')).text()).not.toContain('/l/');
});
