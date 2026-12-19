/**
 * E2E: desktop header navigation of round icon buttons. The section name slides out of the circle
 * on hover and on keyboard focus; the current section keeps it open (docs/design/UNSLOP_REDESIGN.md).
 */
import { test, expect } from './fixtures';
import type { Locator } from '@playwright/test';

/** Rendered width of the label column: ~0 while collapsed, the text width when open. */
const labelWidth = (link: Locator) =>
  link.getByTestId('icon-nav-label').evaluate(el => el.getBoundingClientRect().width);

test.describe('Навігація в шапці', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => window.localStorage.setItem('cookie_consent', 'necessary'));
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto('/');
  });

  test('підпис виїжджає з кружка при наведенні миші', async ({ page }) => {
    const link = page.getByRole('navigation', { name: 'Розділи сайту' }).getByRole('link', { name: 'Каталог Україна' });
    // The label is the accessible name even while it is collapsed.
    await expect(link).toBeVisible();
    await expect.poll(() => labelWidth(link)).toBeLessThan(2);

    await link.hover();
    await expect.poll(() => labelWidth(link)).toBeGreaterThan(40);

    await page.mouse.move(0, 400);
    await expect.poll(() => labelWidth(link)).toBeLessThan(2);
  });

  test('підпис виїжджає при фокусі з клавіатури', async ({ page }) => {
    const nav = page.getByRole('navigation', { name: 'Розділи сайту' });
    const first = nav.getByRole('link').first();
    await expect.poll(() => labelWidth(first)).toBeLessThan(2);

    // Logo first, then Tab: the first section link gets keyboard focus (:focus-visible).
    await page.getByRole('banner').getByRole('link').first().focus();
    await page.keyboard.press('Tab');
    await expect(first).toBeFocused();
    await expect.poll(() => labelWidth(first)).toBeGreaterThan(40);
  });

  test('поточний розділ показує підпис без наведення', async ({ page }) => {
    await page.goto('/ua');
    const link = page.getByRole('navigation', { name: 'Розділи сайту' }).getByRole('link', { name: 'Каталог Україна' });
    await expect(link).toHaveAttribute('aria-current', 'page');
    await expect.poll(() => labelWidth(link)).toBeGreaterThan(40);
  });
});
