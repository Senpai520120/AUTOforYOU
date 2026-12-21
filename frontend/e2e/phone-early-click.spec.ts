/**
 * E2E: «Показати телефон» до завантаження профілю. Раніше покупця приймали за гостя: капча з'являлася на мить,
 * а натиск губився.
 */
import { test, expect, storageStatePath } from './fixtures';

test.use({ storageState: storageStatePath('buyer') });

test('натиск до завантаження профілю показує номер без капчі', async ({ page, request }) => {
  const { results } = await (await request.get('/api/v1/local/listings/?make=Skoda')).json();
  const { id } = results[0];
  let releaseProfile = () => {};
  const profileHeld = new Promise<void>((resolve) => { releaseProfile = resolve; });
  await page.route(/\/api\/v1\/auth\/profile\//, async (route) => { await profileHeld; await route.continue(); });
  await page.route(new RegExp(`/api/v1/local/listings/${id}/contact/`), (route) => route.fulfill({
    json: { contact_phone: '+380000000000' },
  }));

  const profileRequested = page.waitForRequest(/\/api\/v1\/auth\/profile\//); // React is hydrated by then
  await page.goto(`/local/${id}`);
  await profileRequested;
  await page.getByRole('button', { name: 'Показати телефон' }).first().click();
  await expect(page.getByTestId('guest-phone')).toHaveCount(0);

  releaseProfile();
  await expect(page.getByRole('link', { name: '+380000000000' }).first()).toBeVisible();
});
