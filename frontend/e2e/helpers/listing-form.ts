/**
 * Helpers for the private seller's listing form and the mobile catalog (10.23, 10.24).
 */
import type { Page } from '@playwright/test';
import { expect } from '@playwright/test';

/** Confirmed number of the seller from e2e_seed (users/management/commands/e2e_seed.py, verified_phone). */
export const SELLER_VERIFIED_PHONE = '+380670000001';

/** contact_phone of the seed listings (e2e_seed, `_local_listings`). */
export const SEED_LISTING_PHONE = '+380671112233';

/** 8.3: the fields a listing POST cannot go without. */
export const LISTING_SPECS = { drive_type: 'front', color: 'black', customs_cleared: true, accident: false };

/** 8.3: the same four answers in the form. */
export async function fillSpecs(page: Page) {
  await page.getByLabel('Привід *').selectOption('front');
  await page.getByLabel('Колір *').selectOption('black');
  await page.getByRole('group', { name: 'Розмитнений *' }).getByLabel('Так').check();
  await page.getByRole('group', { name: 'Після ДТП *' }).getByLabel('Ні').check();
}

/**
 * 10.23: for a user with a confirmed phone the «Контактний телефон» field is read-only
 * (the server fills in the number) — we fill it in only if it is editable.
 */
export async function fillContactPhone(page: Page, phone: string) {
  const field = page.getByLabel('Контактний телефон');
  await expect(field).toBeVisible();
  if (await field.isEditable()) await field.fill(phone);
}

/**
 * 10.24: on a narrow screen the catalog filters are collapsed behind the «Фільтри (N)» button. Mobile
 * viewports only.
 * The filters are streamed (Suspense), so wait for the button: `isVisible()` does not wait, and it used to
 * skip this step.
 */
export async function openMobileFilters(page: Page) {
  const toggle = page.getByRole('button', { name: /^Фільтри/ });
  await expect(toggle).toBeVisible();
  // A click before React hydration is lost, so repeat until the panel opens.
  await expect(async () => {
    if ((await toggle.getAttribute('aria-expanded')) === 'false') await toggle.click();
    await expect(toggle).toHaveAttribute('aria-expanded', 'true', { timeout: 1000 });
  }).toPass();
}
