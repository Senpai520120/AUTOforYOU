/**
 * Хелпери форми оголошення частника і мобільного каталогу (10.23, 10.24).
 */
import type { Page } from '@playwright/test';
import { expect } from '@playwright/test';

/** Підтверджений номер seller з e2e_seed (users/management/commands/e2e_seed.py, verified_phone). */
export const SELLER_VERIFIED_PHONE = '+380670000001';

/** contact_phone сид-оголошень (e2e_seed, `_local_listings`). */
export const SEED_LISTING_PHONE = '+380671112233';

/**
 * 10.23: у користувача з підтвердженим телефоном поле «Контактний телефон» лише для читання
 * (номер підставляє сервер) — заповнюємо тільки якщо воно редаговане.
 */
export async function fillContactPhone(page: Page, phone: string) {
  const field = page.getByLabel('Контактний телефон');
  await expect(field).toBeVisible();
  if (await field.isEditable()) await field.fill(phone);
}

/**
 * 10.24: on a narrow screen the catalog filters are collapsed behind the «Фільтри (N)» button. Mobile viewports only.
 * The filters are streamed (Suspense), so wait for the button: `isVisible()` does not wait and used to skip this step.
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
