/**
 * E2E: submission limits and "not wanted" (task 8.5).
 * E2E stack: C2C_ENABLED=true, submission open, DRF limits lifted (E2E_RELAX_THROTTLES), ANTISPAM_MODE —
 * from .env.e2e.
 * The real 429 and hard mode are checked by Django tests (local_listings/tests_submission.py); here 429 is a
 * mocked response.
 * The seller has a confirmed phone (e2e_seed).
 */
import path from 'path';
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { fillContactPhone, LISTING_SPECS, fillSpecs } from './helpers/listing-form';
import { catalogIds } from './helpers/catalog';

async function fillForm(page: Page, description = '[E2E] Ліміти подачі') {
  await page.getByLabel('Марка').fill('Skoda');
  await page.getByLabel('Модель').fill('Fabia');
  await page.getByLabel('Рік').fill('2016');
  await page.getByLabel('Пробіг, км').fill('140000');
  await fillSpecs(page);
  await page.getByLabel('Ціна').fill('7500');
  await page.getByRole('combobox', { name: 'Населений пункт *' }).fill('Вінниц');
  await page.getByRole('option', { name: /^Вінниця/ }).click();
  await page.getByLabel('Опис').fill(description);
  await fillContactPhone(page, '+380501112294');
  await page.locator('input[type=file]').setInputFiles(path.join(__dirname, 'fixtures', 'car-1.jpg'));
}

test.describe('Submission: limits and confirmations (8.5)', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('F4: a deleted photo returns to its place, the hint disappears with both checkboxes', async ({ page }) => {
    await page.goto('/local/new');
    await page.locator('input[type=file]').setInputFiles(['car-1.jpg', 'large-dimensions.jpg'].map(f => path.join(__dirname, 'fixtures', f)));
    const photos = page.locator('img[alt^="Фото"]');
    await expect(photos).toHaveCount(2);
    const first = await photos.first().evaluate((i: HTMLImageElement) => i.decode().then(() => `${i.naturalWidth}x${i.naturalHeight}`));
    await page.getByRole('button', { name: 'Видалити фото' }).first().click();
    await expect(photos).toHaveCount(1);
    await page.getByRole('button', { name: 'Повернути' }).click();
    await expect(photos).toHaveCount(2);
    expect(await photos.first().evaluate((i: HTMLImageElement) => i.decode().then(() => `${i.naturalWidth}x${i.naturalHeight}`))).toBe(first);

    await expect(page.getByTestId('submit-hint')).toBeVisible();
    await page.getByRole('checkbox', { name: /правилами/ }).check();
    await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
    await expect(page.getByTestId('submit-hint')).toBeHidden();
    await expect(page.getByRole('button', { name: 'Надіслати на модерацію' })).toBeEnabled();
  });

  test('success: both checkboxes — listing sent to moderation', async ({ page }) => {
    await page.goto('/local/new');
    await fillForm(page);
    await page.getByRole('checkbox', { name: /правилами/ }).check();
    await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
    await page.getByRole('button', { name: 'Надіслати на модерацію' }).click();
    await expect(page.getByRole('heading', { name: 'Оголошення надіслано на модерацію' })).toBeVisible();
  });

  test('bypass: without «не в розшуку» the button is inactive; direct POST without the checkbox → 400', async ({ page, api }) => {
    await page.goto('/local/new');
    await fillForm(page);
    // F4: the disabled button says what is missing, also to a screen reader.
    const submit = page.getByRole('button', { name: 'Надіслати на модерацію' });
    await expect(submit).toHaveAccessibleDescription('Щоб надіслати, поставте обидві позначки вище.');
    await page.getByRole('checkbox', { name: /правилами/ }).check();
    await expect(submit).toBeDisabled();
    await expect(submit).toHaveAccessibleDescription('Щоб надіслати, підтвердьте, що авто не в розшуку і не в заставі.');

    const seller = await api('seller');
    const cities = await (await seller.get('/api/v1/local/cities/?q=вінниц')).json();
    const resp = await seller.post('/api/v1/local/listings/', {
      data: {
        ...LISTING_SPECS, ...(await catalogIds(seller, 'Skoda', 'Fabia')), year: 2015, mileage_km: 1, price: '1000', currency: 'USD',
        fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan', condition: 'used',
        region: cities[0].region, city: cities[0].id, description: '[E2E]', contact_phone: '+380501112293',
        agreed_to_rules: true,
      },
    });
    expect(resp.status()).toBe(400);
    expect(Object.keys(await resp.json())).toContain('legal_confirmed');
  });

  test('bypass: description longer than the limit from /local/config/ — counter is red, button inactive', async ({ page, request }) => {
    const config = await (await request.get('/api/v1/local/config/')).json();
    expect(config.description_max).toBeGreaterThan(0);
    await page.goto('/local/new');
    await fillForm(page, 'я'.repeat(config.description_max + 1));
    await page.getByRole('checkbox', { name: /правилами/ }).check();
    await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
    await expect(page.getByTestId('description-counter')).toHaveText(`${config.description_max + 1} / ${config.description_max}`);
    await expect(page.getByTestId('description-counter')).toHaveClass(/text-destructive/);
    await expect(page.getByRole('button', { name: 'Надіслати на модерацію' })).toBeDisabled();
  });

  test('limit: 429 from the server — text «Забагато нових оголошень»', async ({ page }) => {
    await page.route('**/api/v1/local/listings/', (route) => route.request().method() === 'POST'
      ? route.fulfill({
        status: 429, contentType: 'application/json',
        body: JSON.stringify({ detail: 'Забагато нових оголошень. Спробуйте пізніше' }),
      })
      : route.continue());
    await page.goto('/local/new');
    await fillForm(page);
    await page.getByRole('checkbox', { name: /правилами/ }).check();
    await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
    await page.getByRole('button', { name: 'Надіслати на модерацію' }).click();
    await expect(page.getByText('Забагато нових оголошень. Спробуйте пізніше')).toBeVisible();
  });
});

test('rules contain points about wanted status and pledge', async ({ page }) => {
  await page.goto('/rules');
  await expect(page.getByText('Оголошення про автомобіль, що перебуває в розшуку.')).toBeVisible();
  await expect(page.getByText(/у заставі або під арештом/)).toBeVisible();
});
