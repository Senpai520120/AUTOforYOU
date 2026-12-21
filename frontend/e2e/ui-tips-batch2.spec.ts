/**
 * E2E: task 10.36, batch 2.
 */
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] } });

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem('cookie_consent', 'necessary'));
});

test('item 22: login has no card frame and keeps legal links in place', async ({ page }) => {
  await page.goto('/login');
  const screen = page.getByTestId('login-screen');
  await expect(screen.getByRole('heading', { name: 'Вхід' })).toBeVisible();
  // No bordered, shadowed container around the form.
  const framed = await screen.evaluate(root =>
    [root, ...root.querySelectorAll('div')].some(el => {
      const cs = getComputedStyle(el);
      return cs.boxShadow !== 'none' && parseFloat(cs.borderTopWidth) > 0;
    }));
  expect(framed).toBe(false);
  const legal = page.getByTestId('login-legal');
  await expect(legal.getByRole('link', { name: 'Умови використання' })).toHaveAttribute('href', '/terms');
  await expect(legal.getByRole('link', { name: 'Політика конфіденційності' })).toHaveAttribute('href', '/privacy');
});
