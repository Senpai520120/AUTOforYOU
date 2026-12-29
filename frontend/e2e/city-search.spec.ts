/**
 * E2E: locality search (task 8.2, A3.2).
 * E2E stack: C2C_ENABLED=true, posting open; reference data — seed_regions (big cities). Same-name villages,
 * apostrophe normalization and KATOTTG import are checked by Django tests (local_listings/tests_places.py).
 */
import path from 'path';
import type { Page, Request } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { fillContactPhone, openMobileFilters, LISTING_SPECS, fillSpecs } from './helpers/listing-form';
import { catalogIds } from './helpers/catalog';

const isSearch = (r: Request) => r.url().includes('/api/v1/local/cities/?');

async function cityBox(page: Page) {
  const box = page.getByRole('combobox', { name: 'Населений пункт *' });
  await expect(box).toBeVisible();
  return box;
}

test.describe('Locality search (8.2)', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('success: ↓ + Enter keys select the item, the region is filled in, the listing is created', async ({ page }) => {
    await page.goto('/local/new');
    await page.getByLabel('Марка').fill('Skoda');
    await page.getByLabel('Модель').fill('Fabia');
    await page.getByLabel('Рік').fill('2017');
    await page.getByLabel('Пробіг, км').fill('120000');
    await fillSpecs(page);
    await page.getByLabel('Ціна').fill('8000');
    const box = await cityBox(page);
    await box.fill('Жмерин');
    await expect(page.getByRole('option', { name: /^Жмеринка · .*Вінницька область/ })).toBeVisible();
    await box.press('ArrowDown');
    await box.press('ArrowUp');
    await box.press('Enter');
    await expect(box).toHaveValue(/^Жмеринка/);
    await page.getByLabel('Опис').fill('[E2E] Пошук міста');
    await fillContactPhone(page, '+380501112299');
    // 8.5: two checkboxes — the rules and «not wanted, not pledged»
    await page.getByRole('checkbox', { name: /правилами/ }).check();
    await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
    // 8.4: without a minimum number of photos the form is not submitted
    await page.locator('input[type=file]').setInputFiles(path.join(__dirname, 'fixtures', 'car-1.jpg'));
    const created = page.waitForResponse((r) => r.url().endsWith('/api/v1/local/listings/') && r.request().method() === 'POST');
    await page.getByRole('button', { name: /Подати|Опублікувати|Надіслати/ }).last().click();
    const resp = await created;
    expect(resp.status()).toBe(201);
    const body = await resp.json();
    const req = resp.request().postDataJSON();
    expect(req.city).toBe(body.city);
    expect(typeof req.region).toBe('number');
  });

  test('bypass: nothing found — hint; without a selection the form is not submitted', async ({ page }) => {
    await page.goto('/local/new');
    const box = await cityBox(page);
    await box.fill('Неіснуючепоселення');
    await expect(page.getByText('Нічого не знайдено. Перевірте написання.')).toBeVisible();
    await page.getByLabel('Марка').fill('Skoda');
    // 8.5: the button is active only with both checkboxes — we set them to check exactly the empty fields
    await page.getByRole('checkbox', { name: /правилами/ }).check();
    await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
    await expectNoRequest(
      page, (r) => r.url().endsWith('/api/v1/local/listings/') && r.method() === 'POST',
      async () => { await page.getByRole('button', { name: /Подати|Опублікувати|Надіслати/ }).last().click(); },
    );
  });

  test('bypass: a request shorter than the minimum is not sent', async ({ page }) => {
    await page.goto('/local/new');
    const box = await cityBox(page);
    await expectNoRequest(page, isSearch, async () => { await box.fill('Ж'); }, 1000);
  });

  test('bypass: city from another region via API → 400', async ({ api }) => {
    const seller = await api('seller');
    const regions = await (await seller.get('/api/v1/local/regions/')).json();
    const [a, b] = regions as { id: number }[];
    const citiesB = await (await seller.get(`/api/v1/local/regions/${b.id}/cities/`)).json();
    const resp = await seller.post('/api/v1/local/listings/', {
      data: {
        ...LISTING_SPECS, ...(await catalogIds(seller, 'Skoda', 'Fabia')), year: 2015, mileage_km: 1, price: '1', currency: 'USD', fuel_type: 'petrol',
        transmission: 'manual', body_type: 'sedan', condition: 'used', region: a.id, city: citiesB[0].id,
        description: '[E2E] чуже місто', contact_phone: '+380501112298', agreed_to_rules: true, legal_confirmed: true,
      },
    });
    expect(resp.status()).toBe(400);
    expect(Object.keys(await resp.json())).toContain('city');
  });
});

test.describe('Catalog filter (8.2) @mobile', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('in /ua the item chosen by search gets into the filter (by tap on mobile) @mobile', async ({ page }, testInfo) => {
    // WebKit emulation (iPhone 13) on Windows: a tap on an item sometimes times out, sometimes does not reach
    // the choice
    // (3 fix attempts in 8.2: pointerdown, click, pointerup). In mobile-chrome it passes. Needs a check on a
    // real iPhone.
    test.fixme(testInfo.project.name === 'mobile-safari', '8.2-safari-tap → перевірити CityAutocomplete на реальному iOS');
    await page.goto('/ua');
    await openMobileFilters(page);
    await page.getByRole('button', { name: /^Більше фільтрів/ }).click();
    const filters = page.getByRole('combobox', { name: 'Населений пункт', exact: true });
    await filters.fill('Вінниц');
    await page.getByRole('option', { name: /^Вінниця/ }).tap();
    await expect(filters).toHaveValue(/^Вінниця/);
  });
});
