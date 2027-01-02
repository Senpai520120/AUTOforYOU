/**
 * E2E: make/model catalogue (8.1). Data: e2e_seed (`_vehicle_catalog`), seller's active Skoda Octavia,
 * the alias «vw» of Volkswagen.
 */
import { test, expect, storageStatePath } from './fixtures';
import { catalogIds } from './helpers/catalog';
import { LISTING_SPECS, fillSpecs } from './helpers/listing-form';

test.describe('Vehicle catalogue (8.1): catalog filter', () => {
  test('success: make and model go to the URL as ids and survive a reload', async ({ page }) => {
    await page.goto('/ua');
    await page.getByLabel('Марка', { exact: true }).fill('skoda');
    await page.getByLabel('Модель', { exact: true }).fill('Octavia');
    await expect(page).toHaveURL(/make_id=\d+&model_id=\d+/);
    await expect(page.getByRole('article').filter({ hasText: 'Skoda Octavia' }).first()).toBeVisible();
    await page.reload();
    await expect(page.getByLabel('Марка', { exact: true })).toHaveValue(/skoda/i);
    await expect(page.getByLabel('Модель', { exact: true })).toHaveValue('Octavia');
  });

  test('success: a model typed before the list of models has loaded is applied without leaving the field', async ({ page }) => {
    let release = () => {};
    const typed = new Promise<void>((resolve) => { release = resolve; });
    await page.route('**/api/v1/local/makes/*/models/**', async (route) => { await typed; await route.continue(); });
    await page.goto('/ua');
    await page.getByLabel('Марка', { exact: true }).fill('skoda');
    await expect(page).toHaveURL(/make_id=\d+$/);
    await page.getByLabel('Модель', { exact: true }).fill('Octavia');
    release();
    await expect(page).toHaveURL(/make_id=\d+&model_id=\d+/);
  });

  test('success: an old link with a text alias still works', async ({ page }) => {
    const resp = await page.request.get('/api/v1/local/listings/?make=skoda');
    expect((await resp.json()).count).toBeGreaterThan(0);
    await page.goto('/ua?make=vw');
    await expect(page.getByLabel('Марка', { exact: true })).toHaveValue('vw');
    await expect(page.getByRole('alert').filter({ hasText: 'Некоректні' })).toHaveCount(0);
  });
});

test.describe('Vehicle catalogue (8.1): listing form', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('bypass: a model of another make is refused by the API', async ({ api }) => {
    const seller = await api('seller');
    const cities = await (await seller.get('/api/v1/local/cities/?q=вінниц')).json();
    const skoda = await catalogIds(seller, 'Skoda', 'Fabia');
    const vw = await catalogIds(seller, 'Volkswagen', 'Golf');
    const resp = await seller.post('/api/v1/local/listings/', {
      data: {
        ...LISTING_SPECS, make_id: skoda.make_id, model_id: vw.model_id, year: 2015, mileage_km: 1, price: '1000', currency: 'USD',
        fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan', condition: 'used',
        region: cities[0].region, city: cities[0].id, description: '[E2E] чужа модель',
        contact_phone: '+380501112291', agreed_to_rules: true, legal_confirmed: true,
      },
    });
    expect(resp.status()).toBe(400);
    expect((await resp.json()).model_id).toContain('Модель не належить обраній марці');
  });

  test('success: a body the model hardly ever has gets a hint, a usual one does not', async ({ page }) => {
    await page.goto('/local/new');
    const body = page.getByLabel('Тип кузова');
    const hint = page.getByText('Volkswagen Golf майже не буває з кузовом');
    await body.selectOption({ label: 'Седан' });
    await expect(hint).toHaveCount(0);
    await page.getByLabel('Марка').fill('Volkswagen');
    await page.getByLabel('Модель').fill('Golf');
    await expect(hint).toBeVisible();
    await expect(body).toHaveAccessibleDescription(/кузовом «Седан»/);
    await body.selectOption({ label: 'Хетчбек' });
    await expect(hint).toHaveCount(0);
  });

  test('error: an unknown make is not sent, the form asks to pick one from the list', async ({ page }) => {
    const posts: string[] = [];
    page.on('request', (r) => { if (r.url().endsWith('/local/listings/') && r.method() === 'POST') posts.push(r.url()); });
    await page.goto('/local/new');
    await page.getByLabel('Марка').fill('Невідома');
    await page.getByLabel('Модель').fill('X');
    await page.getByLabel('Рік').fill('2019');
    await page.getByLabel('Пробіг, км').fill('1');
    await fillSpecs(page);
    await page.getByLabel('Ціна').fill('1000');
    await page.getByRole('combobox', { name: 'Населений пункт *' }).fill('Вінниц');
    await page.getByRole('option', { name: /^Вінниця/ }).click();
    await page.getByRole('checkbox', { name: /правилами/ }).check();
    await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
    await page.getByRole('button', { name: 'Надіслати на модерацію' }).click();
    await expect(page.getByRole('alert').filter({ hasText: 'Оберіть марку зі списку' })).toBeVisible();
    expect(posts).toHaveLength(0);
  });
});
