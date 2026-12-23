/**
 * E2E: 9.8 catalog filters (engine volume, photos, seller type, several makes). Which ads match is covered by
 * Django tests; here the form, the URL, the counter and the reset.
 */
import { test, expect } from './fixtures';
import { catalogIds } from './helpers/catalog';

test.describe('Фільтри каталогу (9.8)', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('успіх: фільтри й дві марки потрапляють в URL, лишаються після перезавантаження і скидаються', async ({ page, request }) => {
    const toyota = (await catalogIds(request, 'Toyota', 'Camry')).make_id;
    const skoda = (await catalogIds(request, 'Skoda', 'Fabia')).make_id;
    await page.goto('/ua');

    const make = page.getByLabel('Марка', { exact: true });
    await make.fill('Toyota');
    await page.getByRole('button', { name: 'Ще одна марка' }).click();
    await expect(page.getByLabel('Модель', { exact: true })).toBeDisabled();
    await make.fill('Skoda');
    await page.getByRole('button', { name: /^Більше фільтрів/ }).click();
    await page.getByLabel('Двигун від, см³').fill('1200');
    await page.getByLabel('Двигун до, см³').fill('3000');
    await page.getByLabel('Продавець').selectOption({ label: 'Приватна особа' });
    await page.getByLabel('Фото', { exact: true }).selectOption({ label: 'Лише з фото' });
    await page.getByRole('button', { name: 'Застосувати' }).click();

    await expect(page).toHaveURL((url) =>
      url.searchParams.get('make_id') === `${toyota},${skoda}`
      && url.searchParams.get('engine_cc_min') === '1200'
      && url.searchParams.get('engine_cc_max') === '3000'
      && url.searchParams.get('seller_type') === 'private'
      && url.searchParams.get('with_photos') === 'true'
      && !url.searchParams.has('model_id'));

    await page.reload();
    const picked = page.getByRole('list', { name: 'Обрані марки' });
    await expect(picked.getByRole('button')).toHaveText(['Toyota', 'Skoda']);
    await expect(page.getByLabel('Двигун від, см³')).toHaveValue('1200');
    await expect(page.getByLabel('Фото', { exact: true })).toHaveValue('true');

    await picked.getByRole('button', { name: 'Прибрати марку Toyota' }).click();
    // one make left: it is back in the field and its models can be chosen again
    await expect(picked).toHaveCount(0);
    await expect(make).toHaveValue('Skoda');
    await expect(page.getByLabel('Модель', { exact: true })).toBeEnabled();

    await page.getByRole('button', { name: 'Скинути фільтри' }).click();
    await expect(page).toHaveURL((url) => url.search === '');
    await expect(make).toHaveValue('');
  });

  test('обхід: некоректне значення в посиланні — підказка і скидання', async ({ page }) => {
    await page.goto('/ua?seller_type=shop');
    await expect(page.getByTestId('ua-filter-error')).toContainText('Некоректні параметри фільтра');
    await page.getByTestId('ua-filter-error').getByRole('link', { name: 'Скинути фільтри' }).click();
    await expect(page).toHaveURL((url) => url.search === '');
  });
});
