/**
 * E2E: the sign-in check fails for a moment. A signed-in person used to be taken for a guest and sent to /login.
 */
import type { Page, Route } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

const PROFILE = '**/api/v1/auth/profile/';
const REFRESH = '**/api/v1/auth/token/refresh/';
const PRIVATE_PAGE = '/me/calculations';

const notice = (page: Page) => page.getByRole('main').getByRole('alert')
  .filter({ hasText: 'Не вдалося завантажити ваш профіль' });
const retryButton = (page: Page) => notice(page).getByRole('button', { name: 'Спробувати ще раз' });
const title = (page: Page) => page.getByRole('heading', { name: 'Мої розрахунки', level: 1 });

const answer = (status: number) => (route: Route) => route.fulfill({ status, json: { detail: 'e2e' } });
const FAILURES: [string, (route: Route) => Promise<void>][] = [
  ['429', answer(429)],
  ['503', answer(503)],
  ['немає мережі', (route) => route.abort()],
];

test.describe('login check failure', () => {
  test.use({ storageState: storageStatePath('buyer') });

  for (const [name, fail] of FAILURES) {
    test(`${name}: сторінка лишається, повтор відкриває кабінет`, async ({ page }) => {
      await page.route(PROFILE, fail);
      await page.goto(PRIVATE_PAGE);
      await expect(notice(page)).toBeVisible();
      await expect(page).toHaveURL(new RegExp(`${PRIVATE_PAGE}$`));

      await page.unroute(PROFILE);
      await retryButton(page).click();
      await expect(title(page)).toBeVisible();
      await expect(notice(page)).toHaveCount(0);
    });
  }

  test('the menus do not offer to sign in to a person who may be signed in', async ({ page, header }) => {
    await page.route(PROFILE, answer(503));
    await page.goto(PRIVATE_PAGE);
    await expect(notice(page)).toBeVisible();
    await expect(header.loginLink).toHaveCount(0);

    await page.setViewportSize({ width: 390, height: 844 });
    const menu = await header.openMenu();
    await expect(menu.getByRole('group', { name: 'Каталог' })).toBeVisible();
    await expect(menu.getByRole('link', { name: 'Увійти' })).toHaveCount(0);
  });

  test('the access token expired, and the session refresh answered 503: this is not a logout', async ({ page }) => {
    await page.route(PROFILE, answer(401));
    await page.route(REFRESH, answer(503));
    await page.goto(PRIVATE_PAGE);
    await expect(notice(page)).toBeVisible();
    await expect(page).toHaveURL(new RegExp(`${PRIVATE_PAGE}$`));
  });

  test('the network is back: the check repeats itself', async ({ page }) => {
    await page.route(PROFILE, answer(503));
    await page.goto(PRIVATE_PAGE);
    await expect(notice(page)).toBeVisible();
    await page.unroute(PROFILE);
    await page.evaluate(() => window.dispatchEvent(new Event('online')));
    await expect(title(page)).toBeVisible();
  });

  test('there is truly no session: login with a return to the same page', async ({ page, context }) => {
    // The server refuses the refresh and drops the cookies, the hint among them. The real session is not touched.
    await page.route(PROFILE, answer(401));
    await page.route(REFRESH, async (route) => {
      await context.clearCookies({ name: 'has_session' });
      await answer(401)(route);
    });
    await page.goto(PRIVATE_PAGE);
    await expect(page).toHaveURL(`/login?next=${encodeURIComponent(PRIVATE_PAGE)}`);
    await expect(notice(page)).toHaveCount(0);
  });
});
