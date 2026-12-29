/**
 * E2E: a click made before the profile has loaded. A signed-in buyer used to be taken for a guest and sent to /login.
 */
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

/** Holds the profile answer until `release()`. `requested` resolves when React is hydrated and has asked for it. */
async function holdProfile(page: Page) {
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route('**/api/v1/auth/profile/', async (route) => {
    await held;
    await route.continue();
  });
  return { release, requested: page.waitForRequest('**/api/v1/auth/profile/') };
}

async function firstListingUrl(page: Page): Promise<string> {
  const resp = await page.request.get('/api/v1/local/listings/?make=Skoda&model=Octavia');
  expect(resp.status()).toBe(200);
  return `/local/${(await resp.json()).results[0].id}`;
}

test.describe('click before the profile loads', () => {
  test.describe('buyer', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('the heart adds to favorites, does not lead to login', async ({ page }) => {
      // The answers are mocked: the buyer's real favorites belong to other specs running in parallel.
      await page.route('**/api/v1/favorites/status/**', (route) => route.fulfill({ json: { is_favorite: false } }));
      await page.route('**/api/v1/favorites/', (route) => route.fulfill({ status: 201, json: {} }));
      const url = await firstListingUrl(page);
      const { release, requested } = await holdProfile(page);
      await page.goto(url);
      await requested;
      const added = page.waitForRequest((r) => r.url().endsWith('/api/v1/favorites/') && r.method() === 'POST');
      await page.getByRole('button', { name: 'Додати в обране' }).first().click();
      release();
      await added;
      await expect(page.getByRole('button', { name: 'Прибрати з обраного' }).first()).toBeVisible();
      await expect(page).toHaveURL(new RegExp(`${url}$`));
    });

    for (const name of ['Зберегти пошук', 'Написати продавцю']) {
      test(`«${name}» відкриває вікно`, async ({ page }) => {
        const url = name === 'Зберегти пошук' ? '/ua?make=Skoda' : await firstListingUrl(page);
        const { release, requested } = await holdProfile(page);
        await page.goto(url);
        await requested;
        await page.getByRole('button', { name }).first().click();
        release();
        await expect(page.getByRole('dialog', { name })).toBeVisible();
      });
    }
  });

  test('guest: the heart leads to login', async ({ page }) => {
    await page.goto(await firstListingUrl(page));
    await page.getByRole('button', { name: 'Додати в обране' }).first().click();
    await expect(page).toHaveURL(/\/login/);
  });
});
