/**
 * E2E: «buy this one or import a similar one» on a private ad (4.12) and the links to masters under it (9.63).
 * Data: e2e_seed gives the Skoda Octavia an analog price and the Ford Focus none; the master works in the city of
 * both ads. The stack runs with BUY_VS_IMPORT_ENABLED=true and SERVICES_ENABLED=true.
 */
import type { APIRequestContext, Page, Request } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { ONE_LOOK, PAGE_CACHE } from './helpers/timeouts';

const isLeadPost = (r: Request) => r.url().endsWith('/api/v1/leads/') && r.method() === 'POST';

async function adId(request: APIRequestContext, make: string, model: string): Promise<number> {
  const res = await request.get(`/api/v1/local/listings/?make=${make}`);
  expect(res.status()).toBe(200);
  const ad = (await res.json()).results.find((l: { model: string }) => l.model === model);
  expect(ad, `${make} ${model} from e2e_seed`).toBeTruthy();
  return ad.id;
}

/** The site settings are cached for a minute, so the first render may predate the stack flags. */
async function openAd(page: Page, id: number) {
  await expect(async () => {
    await page.goto(`/local/${id}`);
    await expect(page.getByTestId('buy-vs-import')).toBeVisible(ONE_LOOK);
  }).toPass(PAGE_CACHE);
  return page.getByTestId('buy-vs-import');
}

test.describe('Buy or import (4.12): signed in', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('success: the estimate, its notes and a request with the calculation', async ({ page }) => {
    test.setTimeout(150_000);
    const id = await adId(page.request, 'Skoda', 'Octavia');
    const { estimate } = await (await page.request.get(`/api/v1/local/listings/${id}/import-estimate/`)).json();
    expect(estimate.is_estimate).toBe(true);

    const block = await openAd(page, id);
    const total = block.getByTestId('import-total').locator('span').first();
    await expect(total).toContainText('орієнтовно');
    await expect(block.getByTestId('import-total'))
      .toContainText(new RegExp(String(Math.round(Number(estimate.total_usd_full))).replace(/\B(?=(\d{3})+$)/g, '\\D?')));
    const [y, m, d] = estimate.rates_date.split('-');
    await expect(block.getByTestId('import-disclaimer')).toContainText('не публічна оферта');
    await expect(block.getByTestId('import-disclaimer')).toContainText(`${d}.${m}.${y}`);

    await block.getByRole('button', { name: 'Пригнати такий же' }).click();
    const form = page.getByTestId('lead-form');
    await expect(form.getByLabel(/Бюджет/)).toHaveValue(String(Math.round(Number(estimate.total_usd_full))));
    await form.getByLabel("Ім'я").fill('[E2E] Пригнати схоже');
    await form.getByLabel('Телефон').fill('0671234568');

    await form.getByLabel(/передачу моїх контактних даних партнеру/).check();
    await expectNoRequest(page, isLeadPost, async () => {
      await form.getByRole('button', { name: 'Надіслати' }).click();
    });
    await expect(page.getByText('Потрібна згода на обробку персональних даних.')).toBeVisible();

    await form.getByLabel(/обробку персональних даних/).check();
    const [response] = await Promise.all([
      page.waitForResponse(r => isLeadPost(r.request())),
      form.getByRole('button', { name: 'Надіслати' }).click(),
    ]);
    expect(response.status()).toBe(201);
    expect(response.request().postDataJSON()).toMatchObject({
      source: 'local_listing', local_listing_id: id, calculation_id: estimate.calculation_id,
    });
    const { public_id: publicId } = await response.json();
    await expect(page.getByTestId('lead-success')).toContainText(publicId);

    await page.goto('/me/leads');
    await expect(page.getByText(publicId)).toBeVisible();
  });
});

test.describe('Buy or import (4.12): guest', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('no analog price: no figure, only the request', async ({ page }) => {
    test.setTimeout(150_000);
    const block = await openAd(page, await adId(page.request, 'Ford', 'Focus'));
    await expect(block.getByRole('button', { name: 'Дізнатися вартість пригону' })).toBeVisible();
    await expect(block.getByTestId('import-total')).toHaveCount(0);
    await expect(block.getByTestId('import-disclaimer')).toHaveCount(0);
  });

  test('bypass: an ad that is not public has no estimate', async ({ page, playwright, baseURL }) => {
    const owner = await playwright.request.newContext({ baseURL, storageState: storageStatePath('seller') });
    const mine = (await (await owner.get('/api/v1/local/my-listings/')).json()).results;
    await owner.dispose();
    const pending = mine.find((l: { status: string }) => l.status === 'pending');
    expect(pending, 'a pending ad from e2e_seed').toBeTruthy();
    expect((await page.request.get(`/api/v1/local/listings/${pending.id}/import-estimate/`)).status()).toBe(404);
  });

  test('masters of the city of the car are linked under the ad', async ({ page }) => {
    test.setTimeout(150_000);
    const id = await adId(page.request, 'Skoda', 'Octavia');
    const { city } = await (await page.request.get(`/api/v1/local/listings/${id}/`)).json();
    const links = page.getByTestId('masters-links');
    await expect(async () => {
      await page.goto(`/local/${id}`);
      await expect(links).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await links.getByRole('link', { name: 'Автоелектрик' }).click();
    await expect(page).toHaveURL(new RegExp(`/services/avtoelektryk\\?city=${city}$`));
    await expect(page.getByTestId('pro-card').filter({ hasText: '[E2E] Майстер' })).toBeVisible();
  });
});
