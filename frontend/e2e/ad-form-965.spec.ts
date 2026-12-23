/**
 * E2E: the ad form of 9.65 - the volume in litres, the origin with its badge and filter, the number of doors.
 * The rules themselves are covered by Django tests (local_listings/tests_form_965.py).
 */
import type { APIRequestContext } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { catalogIds } from './helpers/catalog';
import { LISTING_SPECS } from './helpers/listing-form';
import { approveInAdmin } from './helpers/moderation';
import { addPhoto } from './helpers/priced-listing';

/** As a VIN autofill gives it: not a round number of litres. */
const EXACT_CC = 1598;

async function createListing(seller: APIRequestContext, extra: Record<string, unknown>): Promise<number> {
  const [city] = await (await seller.get('/api/v1/local/cities/?q=вінниц')).json();
  const created = await seller.post('/api/v1/local/listings/', {
    data: {
      ...LISTING_SPECS, ...(await catalogIds(seller, 'Skoda', 'Fabia')), year: 2016, mileage_km: 1, price: '1000',
      currency: 'USD', fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan', condition: 'used',
      region: city.region, city: city.id, description: `[E2E] ad form ${Date.now() % 100000}`,
      contact_phone: '+380501112290', agreed_to_rules: true, legal_confirmed: true, ...extra,
    },
  });
  expect(created.status()).toBe(201);
  return (await created.json()).id;
}

test.describe('Форма оголошення (9.65)', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('обʼєм у літрах: точне значення не переписується, 1,6 стає 1600', async ({ page, api }) => {
    const seller = await api('seller');
    const id = await createListing(seller, { engine_cc: EXACT_CC });
    const stored = async () => (await (await seller.get(`/api/v1/local/listings/${id}/`)).json()).engine_cc;
    const volume = page.getByLabel("Об'єм двигуна, л");

    await page.goto(`/local/${id}/edit`);
    await expect(volume).toHaveValue('1,6');
    await page.getByLabel('Пробіг, км *').fill('2');
    await page.getByRole('button', { name: 'Зберегти зміни' }).click();
    await expect(page).toHaveURL(new RegExp(`/local/${id}$`));
    expect(await stored()).toBe(EXACT_CC);

    await page.goto(`/local/${id}/edit`);
    await volume.fill('20');
    await page.getByRole('button', { name: 'Зберегти зміни' }).click();
    await expect(page.getByText("Вкажіть об'єм двигуна в літрах від 0,5 до 10, наприклад 1,6.")).toBeVisible();
    await volume.fill('1,6');
    await page.getByRole('button', { name: 'Зберегти зміни' }).click();
    await expect(page).toHaveURL(new RegExp(`/local/${id}$`));
    expect(await stored()).toBe(1600);
    await expect(page.getByText('1,6 л', { exact: true })).toBeVisible();
    expect((await seller.delete(`/api/v1/local/listings/${id}/`)).status()).toBe(204);
  });

  test('пригін з Кореї і двері: позначка, фільтр, скидання', async ({ browser, page, api }) => {
    const seller = await api('seller');
    const id = await createListing(seller, { import_origin: 'korea', doors: 5 });
    await addPhoto(seller, id);
    await approveInAdmin(browser, id);

    await page.goto('/ua');
    await page.getByRole('button', { name: /^Більше фільтрів/ }).click();
    await page.getByLabel('Звідки пригнано').selectOption({ label: 'З Кореї' });
    await page.getByLabel('Кількість дверей').selectOption('5');
    await page.getByRole('button', { name: 'Застосувати' }).click();
    await expect(page).toHaveURL((url) =>
      url.searchParams.get('import_origin') === 'korea' && url.searchParams.get('doors') === '5');
    await expect(page.locator(`a[href="/local/${id}"]`).first()).toBeVisible();
    await expect(page.getByTestId('origin-badge').first()).toHaveText('Пригнано з Кореї · зі слів продавця');

    await page.getByRole('button', { name: 'Скинути фільтри' }).click();
    await expect(page).toHaveURL((url) => url.search === '');
    await expect(page.getByLabel('Звідки пригнано')).toHaveValue('');
    expect((await seller.delete(`/api/v1/local/listings/${id}/`)).status()).toBe(204);
  });
});
