/**
 * E2E: 9.8 radius search in the catalog of private ads. Which ads are inside the circle is covered by Django
 * tests;
 * here - the form, the URL, the empty state and the chip. e2e_seed puts its ads in Vinnytsia; Zhmerynka is
 * about 40 km
 * away and has none.
 */
import { test, expect } from './fixtures';

test.describe('search «city + radius» (9.8)', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('success: an empty city - the radius from the empty state, distance on the card and removing the radius', async ({ page }) => {
    await page.goto('/ua');
    await page.getByRole('button', { name: /^Більше фільтрів/ }).click();
    const radius = page.getByLabel('Радіус пошуку');
    await expect(radius).toBeDisabled();

    await page.getByRole('combobox', { name: 'Населений пункт' }).fill('Жмер');
    await page.getByRole('option', { name: /^Жмеринка/ }).click();
    await expect(radius).toBeEnabled();

    await page.getByRole('link', { name: 'Шукати в радіусі 100 км' }).click();
    await expect(page).toHaveURL((url) => url.searchParams.get('radius_km') === '100' && url.searchParams.has('city'));
    await expect(page.getByText(/^≈ \d+ км від: Жмеринка$/).first()).toBeVisible();
    await expect(radius).toHaveValue('100');

    await page.getByRole('button', { name: 'Прибрати радіус 100 км' }).click();
    await expect(page).toHaveURL((url) => !url.searchParams.has('radius_km') && url.searchParams.has('city'));
    await expect(page.getByRole('link', { name: 'Шукати в радіусі 100 км' })).toBeVisible();
  });

  test('bypass: a disallowed radius in the link - a hint about an invalid filter', async ({ page }) => {
    await page.goto('/ua?city=1&radius_km=30');
    await expect(page.getByTestId('ua-filter-error')).toContainText('Некоректні параметри фільтра');
  });
});
