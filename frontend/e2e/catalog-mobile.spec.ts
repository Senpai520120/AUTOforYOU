/**
 * E2E 10.24: catalog /ua on mobile — collapsed filters with a counter, "≈ $" on the card,
 * empty result with a reset and a link to the calculator.
 */
import { test, expect } from './fixtures';
import { openMobileFilters } from './helpers/listing-form';
import { expectNoRequest } from './helpers/network';

/** The filters wait 800 ms after the last key: a longer silence shows that nothing is going to be sent. */
const LONGER_THAN_TYPING_PAUSE_MS = 1500;

type Flags = { c2c_enabled: boolean };
let flags: Flags;

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const res = await ctx.get('/api/v1/site-settings/');
  expect(res.status()).toBe(200);
  flags = await res.json();
  await ctx.dispose();
});

test.describe('Catalog /ua on mobile @mobile', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!flags.c2c_enabled, 'C2C вимкнено (E2E_C2C=off)');
    await page.setViewportSize({ width: 375, height: 812 });
  });

  test('filters collapsed, counter after applying, expanding works', async ({ page }) => {
    await page.goto('/ua');
    const toggle = page.getByRole('button', { name: 'Фільтри', exact: true });
    await expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(page.getByLabel('Марка', { exact: true })).toBeHidden();

    await toggle.click();
    await expect(toggle).toHaveAttribute('aria-expanded', 'true');
    await page.getByLabel('Марка', { exact: true }).fill('Renault');
    await page.getByRole('button', { name: /^Показати/ }).click();

    await expect(page).toHaveURL(/[?&](make=Renault|make_id=\d+)(&|$)/);
    await expect(page.getByRole('button', { name: 'Фільтри (1)' })).toHaveAttribute('aria-expanded', 'false');
  });

  test('a make is found by the start of its Cyrillic spelling', async ({ page }) => {
    await page.goto('/ua');
    await openMobileFilters(page);
    await page.getByRole('combobox', { name: 'Марка', exact: true }).pressSequentially('Рен');
    await page.getByRole('option', { name: 'Renault', exact: true }).click();

    await expect(page).toHaveURL(/[?&]make_id=\d+/);
    await expect(page.getByRole('combobox', { name: 'Марка', exact: true })).toHaveValue('Renault');
  });

  test('the button at the bottom of the open panel shows the results on screen', async ({ page }) => {
    await page.goto('/ua');
    await openMobileFilters(page);
    await page.getByRole('combobox', { name: 'Марка', exact: true }).fill('Renault');
    const show = page.getByRole('button', { name: /^Показати \d+ оголошен/ });
    await expect(show).toBeInViewport();
    await show.click();

    await expect(page.getByRole('list', { name: 'Обрані фільтри' })).toBeInViewport();
    await expect(page.getByRole('button', { name: 'Фільтри (1)' })).toHaveAttribute('aria-expanded', 'false');
  });

  test('a year is applied only with all four digits', async ({ page }) => {
    await page.goto('/ua');
    await openMobileFilters(page);
    const year = page.getByLabel('Рік від', { exact: true });
    await expectNoRequest(
      page,
      (r) => new URL(r.url()).searchParams.has('year_min'),
      async () => { await year.pressSequentially('201'); },
      LONGER_THAN_TYPING_PAUSE_MS,
    );
    await year.pressSequentially('5');
    await expect(page).toHaveURL(/year_min=2015/);
  });

  test('listing card in UAH shows "≈ $"', async ({ page }) => {
    await page.goto('/ua?make=Renault&model=Duster');
    const card = page.locator('article').filter({ hasText: 'Renault Duster' }).first();
    await expect(card).toBeVisible();
    await expect(card).toContainText('UAH');
    await expect(card.getByText(/≈ \$/)).toBeVisible();
  });

  test('empty result: reset button and link to the calculator', async ({ page }) => {
    await page.goto('/ua?make=ZzNoSuchMake');
    await expect(page.getByText('За вашими фільтрами нічого не знайдено')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Порахувати пригон з США' })).toHaveAttribute('href', '/calculator');
    await page.getByRole('link', { name: 'Скинути фільтри' }).click();
    await expect(page).toHaveURL(/\/ua$/);
  });
});
