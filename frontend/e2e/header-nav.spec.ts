/**
 * E2E: header navigation (13.12). Every section has a visible text label, and the row neither wraps
 * nor overflows at common desktop widths, signed in or out.
 */
import { test, expect, storageStatePath } from './fixtures';
import type { Page } from '@playwright/test';

async function expectLabelledOneRow(page: Page) {
  const nav = page.getByRole('navigation', { name: 'Розділи сайту' });
  await expect(nav.getByRole('link', { name: 'Ціни за моделями' })).toBeVisible();
  for (const link of await nav.getByRole('link').all()) {
    if (!(await link.isVisible())) continue;
    expect((await link.innerText()).trim()).not.toBe('');
    // One line of text: a wrapped label would make the link taller.
    expect((await link.boundingBox())!.height).toBeLessThan(50);
  }
  const row = page.getByRole('banner').getByTestId('header-row');
  expect((await row.boundingBox())!.height).toBeLessThan(80);
  expect(await row.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

const VISITORS = [
  { who: 'гість', storageState: { cookies: [] as [], origins: [] as [] } },
  { who: 'покупець', storageState: storageStatePath('buyer') },
];

for (const { who, storageState } of VISITORS) {
  test.describe(`Навігація в шапці: ${who}`, () => {
    test.use({ storageState });

    for (const width of [1024, 1280, 1440]) {
      test(`${width} px: підписи видно, один рядок без переповнення`, async ({ page, header }) => {
        await page.setViewportSize({ width, height: 800 });
        await page.goto('/ua'); // carries the header button too: the widest row
        if (who === 'покупець') await expect(header.accountButton).toBeVisible();
        else await expect(header.root.getByRole('link', { name: 'Реєстрація' })).toBeVisible();
        await expectLabelledOneRow(page);
        // What does not fit at 1024 px moves into «Ще» together with its text.
        const nav = page.getByRole('navigation', { name: 'Розділи сайту' });
        await expect(nav.getByRole('link', { name: 'Калькулятор' })).toBeVisible({ visible: width >= 1280 });
        await expect(async () => {
          await nav.getByRole('button', { name: 'Ще' }).click();
          await expect(page.getByRole('menu')).toBeVisible({ timeout: 500 });
        }).toPass();
        await expect(page.getByRole('menuitem', { name: 'Калькулятор' })).toBeVisible({ visible: width < 1280 });
      });
    }
  });
}
