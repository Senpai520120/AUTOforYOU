/**
 * From a car to a master: the check before buying from an ad, and masters for the one who found no car.
 * The seeded "[E2E] Майстер" works in the city of the seeded ads.
 */
import { test, expect, storageStatePath } from './fixtures';

type Ad = { id: number; make: string; model: string; year: number; city: number; city_name: string; status: string };
const MASTER = '[E2E] Майстер';
const NOTHING = '/ua?year_min=1901&year_max=1902';
let ad: Ad;

test.beforeEach(async ({ request }) => {
  const config = await (await request.get('/api/v1/site-settings/')).json();
  test.skip(!config.c2c_enabled || !config.service_feed_enabled, 'C2C or SERVICE_FEED_ENABLED is off');
  const ads: Ad[] = (await (await request.get('/api/v1/local/listings/')).json()).results;
  ad = ads.find((a) => a.status === 'active')!;
});

test.describe('гість', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('каталог без результатів показує майстрів і веде до них @mobile', async ({ page }) => {
    await page.goto(NOTHING);
    await expect(page.getByTestId('ua-empty')).toBeVisible();
    const masters = page.getByTestId('top-masters');
    await expect(masters).toContainText('Вже маєте авто?');
    await masters.getByRole('link', { name: MASTER }).click();
    await expect(page.getByRole('heading', { level: 1, name: MASTER })).toBeVisible();
  });

  test('кнопка перевірки з оголошення веде на вхід і повертає до цього авто', async ({ page }) => {
    await page.goto(`/local/${ad.id}`);
    await page.getByRole('link', { name: 'Перевірити перед покупкою' }).click();
    await expect(page).toHaveURL((url) => url.pathname === '/login'
      && url.searchParams.get('next') === `/services/request?listing=${ad.id}`);
    await expect(page.getByTestId('service-request-notice')).toBeVisible();
  });

  test('скарга видна гостю і веде на вхід', async ({ page }) => {
    await page.goto(`/local/${ad.id}`);
    await page.getByRole('link', { name: 'Поскаржитися' }).click();
    await expect(page).toHaveURL((url) => url.pathname === '/login' && url.searchParams.get('next') === `/local/${ad.id}`);
  });
});

test.describe('покупець', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('заявка на перевірку заповнена з оголошення і публікується', async ({ page }) => {
    await page.goto(`/services/request?listing=${ad.id}`);
    await expect(page.getByTestId('request-car')).toContainText(`${ad.make} ${ad.model}, ${ad.year}`);
    const form = page.getByTestId('open-request-form');
    await expect(form.getByLabel('Послуга').locator('option:checked')).toHaveText('Діагностика');
    await expect(form.getByLabel('Марка')).toHaveValue(ad.make);
    await expect(form.getByLabel('Модель')).toHaveValue(ad.model);
    await expect(form.getByLabel('Рік')).toHaveValue(String(ad.year));
    await expect(form.getByRole('combobox', { name: 'Місто', exact: true })).toHaveValue(String(ad.city));
    const text = `[E2E] Перевірка перед покупкою ${Date.now()}`;
    await form.getByLabel('Що потрібно зробити').fill(text);
    await form.getByRole('button', { name: 'Опублікувати заявку' }).click();
    await expect(page.getByTestId('open-request').filter({ hasText: text })).toContainText(ad.make);
  });

  test('оголошення, якого немає, лишає звичайну порожню форму', async ({ page }) => {
    await page.goto('/services/request?listing=999999999');
    await expect(page.getByTestId('open-request-form').getByLabel('Марка')).toHaveValue('');
    await expect(page.getByTestId('request-car')).toHaveCount(0);
  });
});

test.describe('власник', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('на своєму оголошенні перевірку не пропонують', async ({ page }) => {
    const mine = (await (await page.request.get('/api/v1/local/my-listings/?section=active')).json()).results[0];
    await page.goto(`/local/${mine.id}`);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(page.getByTestId('inspection-offer')).toHaveCount(0);
  });
});
