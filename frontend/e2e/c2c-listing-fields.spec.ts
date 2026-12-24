/**
 * E2E: listing fields, filters and sorting (8.3). Data: e2e_seed - seller's active Skoda Octavia is
 * «customs cleared, no accident, front drive, black».
 */
import { test, expect, storageStatePath } from './fixtures';

test.describe('Listing fields (8.3): catalog', () => {
  test('success: badges, filter «cleared», mileage sorting and reset', async ({ page }) => {
    await page.goto('/ua');
    await expect(page.getByRole('button', { name: 'Скинути фільтри' })).toHaveCount(0);
    await page.getByRole('button', { name: /Більше фільтрів/ }).click();
    await page.getByLabel('Розмитнення').selectOption('true');
    await page.getByRole('button', { name: 'Застосувати' }).click();
    await expect(page).toHaveURL(/customs_cleared=true/);
    const cards = page.getByRole('article');
    await expect(cards.first()).toContainText('Розмитнене');
    await expect(cards.first()).toContainText('Опубліковано');
    await expect(cards.filter({ hasText: 'Не розмитнене' })).toHaveCount(0);
    await page.getByLabel('Сортування').selectOption('mileage_km');
    await expect(page).toHaveURL(/ordering=mileage_km/);
    await page.getByRole('button', { name: 'Скинути фільтри' }).click();
    await expect(page).toHaveURL(/\/ua$/);
  });

  test('bypass: a wrong value shows the filter error, an empty result offers a reset', async ({ page }) => {
    await page.goto('/ua?drive_type=xxx');
    await expect(page.getByTestId('ua-filter-error')).toContainText('Некоректні параметри фільтра');
    await page.goto('/ua?make=ZzNoSuchMake&accident=true');
    await expect(page.getByText('За вашими фільтрами нічого не знайдено')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Скинути фільтри' })).toBeVisible();
  });
});

test.describe('Listing fields (8.3): form', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('bypass: no answers, no submission; the mileage bound comes from the config', async ({ page }) => {
    const config = await (await page.request.get('/api/v1/local/config/')).json();
    await page.goto('/local/new');
    const mileage = page.getByLabel('Пробіг, км');
    await mileage.fill(String(config.mileage_max + 1));
    expect(await mileage.evaluate((el) => (el as HTMLInputElement).validationMessage)).toContain('не може бути більшим');
    const cleared = page.getByRole('group', { name: 'Розмитнений *' }).getByLabel('Так');
    await expect(cleared).not.toBeChecked();
    expect(await cleared.evaluate((el) => (el as HTMLInputElement).validity.valueMissing)).toBe(true);
  });
});
