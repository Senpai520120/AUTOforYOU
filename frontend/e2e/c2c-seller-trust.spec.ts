/**
 * E2E: seller trust and the prepayment banner (task 8.6).
 * E2E stack: C2C_ENABLED=true. Data — e2e_seed: active «Skoda Octavia» of seller,
 * active «Ford Focus» of verified dealer dealer (seller_type=dealer), dialog buyer–seller.
 * The logic "dealer only when verified" and its revocation are checked by Django tests
 * (local_listings/tests_seller_trust.py).
 */
import type { APIRequestContext } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { catalogIds } from './helpers/catalog';
import { LISTING_SPECS } from './helpers/listing-form';

type Item = { id: number; make: string; model: string; status: string };

async function activeListing(ctx: APIRequestContext, make: string, model: string): Promise<number> {
  const body = await (await ctx.get('/api/v1/local/my-listings/')).json();
  const items: Item[] = Array.isArray(body) ? body : body.results;
  const found = items.find((l) => l.make === make && l.model === model && l.status === 'active');
  if (!found) throw new Error(`e2e_seed: немає активного оголошення ${make} ${model}`);
  return found.id;
}

test.describe('Seller trust (8.6)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('success: banner, "on the site since …" and a link to the seller page with their listings', async ({ page, api }) => {
    const id = await activeListing(await api('seller'), 'Skoda', 'Octavia');
    await page.goto(`/local/${id}`);

    const banner = page.getByTestId('scam-warning');
    await expect(banner).toContainText('передоплату');
    await expect(banner.getByRole('link', { name: 'Правила безпечної угоди' })).toHaveAttribute('href', '/rules');

    const block = page.getByTestId('seller-block');
    await expect(block).toContainText(/на сайті з \S+ \d{4}/);
    await expect(page.getByTestId('verified-dealer')).toHaveCount(0);
    await block.getByRole('link', { name: 'Усі оголошення продавця' }).click();

    await expect(page).toHaveURL(/\/sellers\/\d+$/);
    const profile = page.getByTestId('seller-profile');
    await expect(profile).toContainText(/на сайті з \S+ \d{4}/);
    await expect(profile).toContainText('Підтверджених угод:');
    await expect(page.getByRole('heading', { name: /Skoda Octavia/ })).toBeVisible();
  });

  test('success: a verified dealer\'s listing shows the «Перевірений дилер» badge on the page and in the card', async ({ page, api }) => {
    const id = await activeListing(await api('dealer'), 'Ford', 'Focus');
    await page.goto(`/local/${id}`);
    await expect(page.getByTestId('verified-dealer')).toHaveText('✓ Перевірений дилер');
    await page.getByRole('link', { name: 'Усі оголошення продавця' }).click();
    await expect(page.getByTestId('seller-profile').getByTestId('verified-dealer')).toBeVisible();
    await expect(page.locator('article').getByTestId('verified-dealer')).toHaveCount(1);
  });

  test('success: banner in the first-message window and in the dialog above the input field', async ({ page, api }) => {
    const id = await activeListing(await api('seller'), 'Skoda', 'Octavia');
    await page.goto(`/local/${id}`);
    await page.getByRole('button', { name: 'Написати продавцю' }).first().click();
    await expect(page.getByRole('dialog').getByTestId('scam-warning')).toBeVisible();
    await page.getByRole('dialog').getByRole('button', { name: 'Скасувати' }).click();

    await page.goto('/me/messages');
    await page.getByRole('listitem').getByRole('button').first().click();
    await expect(page.getByRole('textbox', { name: 'Повідомлення' })).toBeVisible();
    await expect(page.getByTestId('scam-warning')).toBeVisible();
  });

  test('bypass: empty banner text in settings — no banner', async ({ page, api }) => {
    await page.route('**/api/v1/site-settings/', async (route) => {
      const res = await route.fetch();
      const json = await res.json();
      await route.fulfill({ response: res, json: { ...json, prepayment_warning_text: '' } });
    });
    const id = await activeListing(await api('seller'), 'Skoda', 'Octavia');
    // The banner appears only after the site-settings response: wait for it, then check the absence.
    const settings = page.waitForResponse((r) => r.url().endsWith('/api/v1/site-settings/'));
    await page.goto(`/local/${id}`);
    expect((await (await settings).json()).prepayment_warning_text).toBe('');
    await expect(page.getByTestId('seller-block')).toBeVisible();
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r(null)))));
    await expect(page.getByTestId('scam-warning')).toHaveCount(0);
  });

  test('bypass: /sellers/999999 — «Продавця не знайдено», no crash', async ({ page }) => {
    await page.goto('/sellers/999999');
    await expect(page.getByRole('main').getByText('Продавця не знайдено', { exact: true }).first()).toBeVisible();
    await expect(page.getByTestId('seller-profile')).toHaveCount(0);
    // The way out must lead to an existing page: there is no /local index, the catalog is /ua.
    await page.getByRole('main').getByRole('link', { name: 'До оголошень' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Авто в Україні' })).toBeVisible();
  });

  test('bypass: the seller page and the listing HTML have no email and phone', async ({ page, api }) => {
    const id = await activeListing(await api('seller'), 'Skoda', 'Octavia');
    const detail = await (await page.request.get(`/api/v1/local/listings/${id}/`)).json();
    expect(detail.seller_id).toBeGreaterThan(0);
    for (const [url, marker] of [[`/local/${id}`, 'seller-block'], [`/sellers/${detail.seller_id}`, 'seller-profile']]) {
      const res = await page.request.get(url);
      expect(res.status()).toBe(200);
      const html = await res.text();
      // The footer contains support@e2e.test — we look specifically for the seller's data: email, contact_phone,
      // verified_phone.
      expect(html).toContain(`data-testid="${marker}"`); // the seller block is really rendered on the server
      expect(html).not.toContain('seller@e2e.test');
      expect(html).not.toContain('671112233');
      expect(html).not.toContain('670000001');
    }
  });
});

test.describe('Seller type is determined by the server (8.6)', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('bypass: a regular seller sends seller_type=dealer — listing is private; no type choice in the form', async ({ page, api }) => {
    const seller = await api('seller');
    const cities = await (await seller.get('/api/v1/local/cities/?q=вінниц')).json();
    const resp = await seller.post('/api/v1/local/listings/', {
      data: {
        ...LISTING_SPECS, ...(await catalogIds(seller, 'Skoda', 'Fabia')), year: 2015, mileage_km: 1, price: '1000', currency: 'USD',
        fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan', condition: 'used',
        region: cities[0].region, city: cities[0].id, description: '[E2E] seller_type', contact_phone: '+380501112295',
        agreed_to_rules: true, legal_confirmed: true, seller_type: 'dealer',
      },
    });
    expect(resp.status()).toBe(201);
    const created = await resp.json();
    expect(created.seller_type).toBe('private');
    const mine = await (await seller.get(`/api/v1/local/my-listings/${created.id}/`)).json();
    expect(mine.seller_type).toBe('private');

    await page.goto('/local/new');
    await expect(page.getByLabel('Марка')).toBeVisible();
    await expect(page.getByLabel(/Тип продавця/)).toHaveCount(0);
    await expect(page.getByRole('option', { name: 'Дилер' })).toHaveCount(0);
    await expect(page.getByTestId('posting-as-dealer')).toHaveCount(0);
  });

  test('success: for a verified dealer — the line «Ви публікуєте як перевірений дилер»', async ({ page }) => {
    // The dealer in the seed has no confirmed phone (4.10) and sees the phone step instead of the form;
    // here the seller profile (phone confirmed) is replaced with the dealer flag — exactly the form row is
    // checked.
    await page.route('**/api/v1/auth/profile/', async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const res = await route.fetch();
      const json = await res.json();
      await route.fulfill({ response: res, json: { ...json, is_verified_dealer: true, role: 'dealer' } });
    });
    await page.goto('/local/new');
    await expect(page.getByTestId('posting-as-dealer')).toHaveText('✓ Ви публікуєте як перевірений дилер');
  });
});
