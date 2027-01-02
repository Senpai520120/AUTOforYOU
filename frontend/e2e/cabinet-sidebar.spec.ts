/**
 * E2E: the side panel of the cabinet (9.99) and the sheet «Меню» in the same look.
 */
import AxeBuilder from '@axe-core/playwright';
import type { BrowserContext, Locator, Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { HYDRATION } from './helpers/timeouts';

const PANEL_WIDTH = { expanded: 256, folded: 72 };
const COOKIE = 'cabinet_sidebar';

const panel = (page: Page) => page.getByTestId('side-nav');
const sections = (page: Page) => page.getByRole('navigation', { name: 'Кабінет', exact: true });
/** The heading of the panel. */
const home = (page: Page) => panel(page).getByRole('link', { name: 'Кабінет', exact: true });
const width = (page: Page) => async () => Math.round((await panel(page).boundingBox())!.width);
const remembered = async (context: BrowserContext) => (await context.cookies()).find(c => c.name === COOKIE)?.value;

const fold = (context: BrowserContext, baseURL: string) =>
  context.addCookies([{ name: COOKIE, value: 'collapsed', url: baseURL }]);

const threeNotifications = (page: Page) =>
  page.route('**/api/v1/notifications/unread-count/', route => route.fulfill({ json: { unread_count: 3 } }));

test.describe('9.99 side panel of the cabinet', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('leads to a section and marks it, and only it', async ({ page }) => {
    await page.goto('/me');
    await expect(home(page)).toHaveAttribute('aria-current', 'page');
    await expect(page.getByRole('main').getByTestId('side-nav')).toHaveCount(0);
    // On the right, like the sheet «Меню».
    expect((await panel(page).boundingBox())!.x).toBeGreaterThan((await page.getByRole('main').boundingBox())!.x);

    await sections(page).getByRole('link', { name: 'Мої розрахунки' }).click();
    await expect(page).toHaveURL(/\/me\/calculations$/);
    await expect(sections(page).getByRole('link', { name: 'Мої розрахунки' })).toHaveAttribute('aria-current', 'page');
    await expect(panel(page).locator('[aria-current="page"]')).toHaveCount(1);

    await home(page).click();
    await expect(page).toHaveURL(/\/me$/);
    await expect(home(page)).toHaveAttribute('aria-current', 'page');
  });

  test('stays folded after a reload, with the right width from the server', async ({ page, context }) => {
    await page.goto('/me');
    await expect.poll(width(page)).toBe(PANEL_WIDTH.expanded);

    await panel(page).getByRole('button', { name: 'Згорнути меню' }).click();
    await expect.poll(width(page)).toBe(PANEL_WIDTH.folded);
    expect(await remembered(context)).toBe('collapsed');

    // The first paint, before any script: the server has read the cookie.
    expect(await (await page.request.get('/me')).text()).toContain('aria-label="Розгорнути меню"');
    await page.reload();
    await expect.poll(width(page)).toBe(PANEL_WIDTH.folded);

    await panel(page).getByRole('button', { name: 'Розгорнути меню' }).click();
    await expect.poll(width(page)).toBe(PANEL_WIDTH.expanded);
    expect(await remembered(context)).toBeUndefined();
  });

  test('folded: a name in a tooltip on keyboard focus, read once', async ({ page, context, baseURL }) => {
    await fold(context, baseURL!);
    await page.goto('/me');
    await expect(home(page)).toBeVisible();

    await panel(page).getByRole('button', { name: 'Розгорнути меню' }).focus();
    await page.keyboard.press('Shift+Tab');
    await expect(home(page)).toBeFocused();
    await expect(page.getByRole('tooltip')).toHaveText('Кабінет');
    await expect(home(page)).toHaveAccessibleDescription('');
  });

  test('a counter keeps its number in the name, folded too', async ({ page }) => {
    await threeNotifications(page);
    await page.goto('/me');
    const link = sections(page).getByRole('link', { name: /^Сповіщення\s*3$/ });
    await expect(link).toBeVisible();
    await panel(page).getByRole('button', { name: 'Згорнути меню' }).click();
    await expect(link).toBeVisible();
  });

  test('the whole panel is on the screen without scrolling', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.goto('/me');
    await expect(panel(page).getByRole('button', { name: 'Вийти' })).toBeInViewport({ ratio: 1 });
  });

  for (const width of [1024, 1280, 1440]) {
    test(`${width} px: /me does not overflow`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await page.goto('/me');
      await expect(home(page)).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    });
  }

  for (const state of ['expanded', 'folded'] as const) {
    test(`axe: no violations in the ${state} panel`, async ({ page, context, baseURL }) => {
      if (state === 'folded') await fold(context, baseURL!);
      await page.goto('/me');
      await expect(home(page)).toBeVisible();
      const { violations } = await new AxeBuilder({ page }).include('[data-testid="side-nav"]').analyze();
      expect(violations.map(v => v.id)).toEqual([]);
    });
  }

  test('the avatar hides and shows the panel and opens no second menu', async ({ page, header }) => {
    await page.goto('/me/messages');
    await expect(home(page)).toBeVisible();
    await expect(header.accountButton).toHaveAttribute('aria-expanded', 'true');
    const main = page.getByRole('main');
    const beside = (await main.boundingBox())!.width;

    await expect(async () => {
      await header.accountButton.click();
      await expect(panel(page)).toBeHidden(HYDRATION);
    }).toPass();
    await expect(header.accountButton).toHaveAttribute('aria-expanded', 'false');
    await expect.poll(async () => (await main.boundingBox())!.width).toBeGreaterThan(beside);
    await expect(page).toHaveURL(/\/me\/messages$/);
    await expect(page.getByRole('dialog')).toHaveCount(0);

    await header.accountButton.click();
    await expect(panel(page)).toBeVisible();
    await expect(header.accountButton).toHaveAttribute('aria-expanded', 'true');
  });

  test('a hidden panel is back after leaving the cabinet', async ({ page, header }) => {
    await page.goto('/me');
    await expect(async () => {
      await header.accountButton.click();
      await expect(panel(page)).toBeHidden(HYDRATION);
    }).toPass();
    // Client-side, so that the state of the tab survives: a reload would bring the panel back anyway.
    await header.root.getByRole('link', { name: /AUTO\s*forYOU/ }).click();
    await expect(page).toHaveURL(/\/$/);
    await page.goBack();
    await expect(panel(page)).toBeVisible();
  });

  test('not on the home page until the avatar is clicked', async ({ page, header }) => {
    await page.goto('/');
    await expect(header.accountButton).toBeVisible();
    await expect(panel(page)).toHaveCount(0);
  });

  test('a long email does not squeeze the photo of the greeting @mobile', async ({ page }) => {
    await page.route('**/api/v1/auth/profile/', async route => {
      const json = await (await route.fetch()).json();
      await route.fulfill({ json: { ...json, email: `${'long'.repeat(12)}@e2e.test` } });
    });
    await page.setViewportSize({ width: 360, height: 780 });
    await page.goto('/me');
    const box = (await page.getByRole('main').getByRole('link', { name: 'Фото профілю' }).boundingBox())!;
    expect(Math.round(box.width)).toBe(Math.round(box.height));
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  });

  test('not on a phone @mobile', async ({ page }) => {
    await page.goto('/me');
    await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toBeVisible();
    await expect(panel(page)).toBeHidden();
  });

  test('the sheet «Меню» has icons, groups and counters, closes with Esc @mobile', async ({ page, header }) => {
    await threeNotifications(page);
    await page.goto('/me');
    const menu = await header.openMenu();
    await expect(menu.getByRole('group', { name: 'Кабінет' })).toBeVisible();
    const profile = menu.getByRole('link').filter({ has: page.getByTestId('avatar') });
    await expect(profile.getByTestId('avatar')).toBeInViewport();
    await expect(profile).toHaveAttribute('href', '/me/profile');
    await expect(menu.getByRole('group', { name: 'Інформація' })).toBeVisible();
    await expect(menu.getByRole('link', { name: /^Сповіщення\s*3$/ })).toBeVisible();
    const items = menu.getByRole('group').getByRole('link');
    await expect(items).not.toHaveCount(0);
    for (const item of await items.all()) await expect(item.locator('svg')).toHaveCount(1);
    await expect(menu.getByRole('button', { name: 'Вийти' }).locator('svg')).toHaveCount(1);

    // One item is current, and signing out is on the screen without scrolling the list.
    await expect(menu.locator('[aria-current="page"]')).toHaveText(['Кабінет']);
    await expect(menu.getByRole('button', { name: 'Вийти' })).toBeInViewport({ ratio: 1 });

    await page.keyboard.press('Escape');
    await expect(header.burger).toHaveAttribute('aria-expanded', 'false');
  });
});

test.describe('9.99 the panel under the avatar', () => {
  test.use({ storageState: storageStatePath('buyer') });
  const PAGE = '/calculator';
  const EDGE_GAP = 8;

  const expectClosed = async (page: Page, button: Locator) => {
    await expect(panel(page)).toHaveCount(0);
    await expect(button).toHaveAttribute('aria-expanded', 'false');
  };

  for (const width of [1024, 1280, 1920]) {
    test(`${width} px: at the right edge, over the page, which does not move`, async ({ page, header }) => {
      await page.setViewportSize({ width, height: 800 });
      await page.goto(PAGE);
      const heading = page.getByRole('main').getByRole('heading', { level: 1 });
      await expect(heading).toBeVisible();
      const before = await heading.boundingBox();

      await header.openAccountMenu();
      await expect(header.accountButton).toHaveAttribute('aria-expanded', 'true');
      await expect.poll(async () => {
        const box = (await panel(page).boundingBox())!;
        const right = await page.evaluate(() => document.documentElement.clientWidth);
        return Math.round(right - box.x - box.width);
      }).toBe(EDGE_GAP);
      expect(await heading.boundingBox()).toEqual(before);
      await expect(panel(page).getByRole('button', { name: 'Вийти' })).toBeInViewport({ ratio: 1 });
    });
  }

  test('folds to icons with tooltips, stays open, and the next page keeps the choice', async ({ page, header, context }) => {
    await page.goto(PAGE);
    await header.openAccountMenu();
    const edge = async () => {
      const box = (await panel(page).boundingBox())!;
      return Math.round(box.x + box.width);
    };
    await expect.poll(width(page)).toBe(PANEL_WIDTH.expanded);
    // The opening movement is over.
    await panel(page).evaluate(el => Promise.all(el.parentElement!.getAnimations().map(a => a.finished)));
    const right = await edge();

    await panel(page).getByRole('button', { name: 'Згорнути меню' }).click();
    await expect.poll(width(page)).toBe(PANEL_WIDTH.folded);
    await expect.poll(edge).toBe(right);
    await expect(header.accountButton).toHaveAttribute('aria-expanded', 'true');
    const unfold = panel(page).getByRole('button', { name: 'Розгорнути меню' });
    await expect(unfold).toBeFocused();
    await sections(page).getByRole('link', { name: 'Мої розрахунки' }).hover();
    await expect(page.getByRole('tooltip')).toHaveText('Мої розрахунки');
    expect(await remembered(context)).toBe('collapsed');

    await unfold.click();
    await expect.poll(width(page)).toBe(PANEL_WIDTH.expanded);
    await panel(page).getByRole('button', { name: 'Згорнути меню' }).click();

    await sections(page).getByRole('link', { name: 'Мої розрахунки' }).click();
    await expect(page).toHaveURL(/\/me\/calculations$/);
    await expect.poll(width(page)).toBe(PANEL_WIDTH.folded);
  });

  test('closes with a second click, a click outside and a link', async ({ page, header }) => {
    await page.goto(PAGE);
    await header.openAccountMenu();
    await header.accountButton.click();
    await expectClosed(page, header.accountButton);

    await header.openAccountMenu();
    await page.getByRole('main').getByRole('heading', { level: 1 }).click();
    await expectClosed(page, header.accountButton);

    await header.openAccountMenu();
    await expect(sections(page).getByRole('link', { name: 'Калькулятор' })).toHaveAttribute('aria-current', 'page');
    // The page that is already open: the address stays, the panel must not.
    await sections(page).getByRole('link', { name: 'Калькулятор' }).click();
    await expectClosed(page, header.accountButton);

    await header.openAccountMenu();
    await sections(page).getByRole('link', { name: 'Мої розрахунки' }).click();
    await expect(page).toHaveURL(/\/me\/calculations$/);
    // The panel of the cabinet itself, beside the page.
    await expect(panel(page)).toHaveCount(1);
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await page.goBack();
    await expect(page).toHaveURL(new RegExp(`${PAGE}$`));
    await expectClosed(page, header.accountButton);
  });

  test('the heading leads to the cabinet, there is no second link to it', async ({ page, header }) => {
    await page.goto(PAGE);
    await header.openAccountMenu();
    await expect(panel(page).locator('a[href="/me"]')).toHaveCount(1);
    await home(page).click();
    await expect(page).toHaveURL(/\/me$/);
    await expect(page.getByRole('dialog')).toHaveCount(0);
  });

  test('keyboard: focus goes in, Esc closes and gives it back to the avatar', async ({ page, header }) => {
    await page.goto(PAGE);
    await expect(header.accountButton).toBeVisible();
    await expect(async () => {
      await header.accountButton.focus();
      await page.keyboard.press('Enter');
      await expect(panel(page)).toBeVisible(HYDRATION);
    }).toPass();
    await expect(home(page)).toBeFocused();
    await page.keyboard.press('Escape');
    await expectClosed(page, header.accountButton);
    await expect(header.accountButton).toBeFocused();
  });

  for (const [motion, name] of [['reduce', 'none'], ['no-preference', 'account-panel-open']] as const) {
    test(`motion ${motion}: animation ${name}`, async ({ page, header }) => {
      await page.emulateMedia({ reducedMotion: motion });
      await page.goto(PAGE);
      await header.openAccountMenu();
      await expect(page.getByRole('dialog', { name: 'Кабінет' })).toHaveCSS('animation-name', name);
    });
  }

  test('axe: no violations', async ({ page, header }) => {
    await page.goto(PAGE);
    await header.openAccountMenu();
    await expect(home(page)).toBeVisible();
    // The colours are measured when the movement is over.
    await panel(page).evaluate(el => Promise.all(el.parentElement!.getAnimations().map(a => a.finished)));
    const { violations } = await new AxeBuilder({ page }).include('[data-testid="side-nav"]').analyze();
    expect(violations.map(v => v.id)).toEqual([]);
  });
});

test.describe('9.99 a guest', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('has no panel', async ({ page }) => {
    await page.goto('/me');
    await expect(page).toHaveURL(/\/login/);
    await expect(panel(page)).toHaveCount(0);
  });
});
