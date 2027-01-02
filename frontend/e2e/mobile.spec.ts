/**
 * E2E: mobile smoke (mobile-chrome and mobile-safari, see playwright.config.ts).
 * 23-P43 (navigation, messages, no horizontal scroll) and 23-P44 (forms) - task 6.1.
 */
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

type Flags = { c2c_enabled: boolean; c2c_public_posting_enabled: boolean };
let flags: Flags;

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const res = await ctx.get('/api/v1/site-settings/');
  expect(res.status()).toBe(200);
  flags = await res.json();
  await ctx.dispose();
});

const VIEWPORT = { width: 375, height: 812 };

async function noHorizontalScroll(page: Page) {
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
}

/** One 44 px row plus the vertical padding: a wrapped row adds at least 44 px more. */
async function expectOneRowHeader(page: Page) {
  expect((await page.getByTestId('header-row').boundingBox())!.height).toBeLessThan(80);
  await noHorizontalScroll(page);
}

const postingOpen = () => flags.c2c_enabled && flags.c2c_public_posting_enabled;

test.describe('Mobile smoke @mobile', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  for (const [path, heading] of [
    ['/', 'Пригон авто з США під ключ в Україну'],
    ['/ua', 'Авто в Україні'],
    ['/calculator', 'Калькулятор вартості «під ключ»'],
  ] as const) {
    test(`${path} відкривається, h1 видно`, async ({ page }) => {
      const resp = await page.goto(path);
      expect(resp?.status()).toBe(200);
      await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
    });
  }

  test('a calculation in the calculator passes', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    await calculatorPage.price.fill('5000');
    await calculatorPage.engineCc.selectOption('2000');
    await calculatorPage.year.fill('2018');
    await calculatorPage.submit();

    await expect(page.getByRole('heading', { name: 'Деталізація вартості «під ключ»' })).toBeVisible();
    const total = calculatorPage.row('РАЗОМ');
    await expect(total).toBeVisible();
    await expect(total).not.toContainText('—');
  });

  test('login on mobile → /me', async ({ page, loginPage }) => {
    await loginPage.goto();
    await loginPage.login('buyer@e2e.test');

    await expect(page).toHaveURL(/\/me$/);
    await expect(page.getByRole('main').getByText('buyer@e2e.test').first()).toBeVisible();
  });

  test('wrong password on mobile → a message, we stay on /login', async ({ page, loginPage }) => {
    await loginPage.goto();
    await loginPage.login('buyer@e2e.test', 'definitely-wrong-password');

    await expect(loginPage.wrongCredentials).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });

  test('08-Q4: burger → «Авто в Україні» leads to the page, the menu closes', async ({ page, header }) => {
    test.skip(!flags.c2c_enabled, 'C2C вимкнено: пункту каталогу немає');
    await page.goto('/');
    const menu = await header.openMenu();
    await menu.getByRole('link', { name: 'Авто в Україні' }).click();
    await expect(page).toHaveURL(/\/ua$/);
    await expect(header.burger).toHaveAttribute('aria-expanded', 'false');
  });

  test('08-Q4: the «Авто в Україні» item in the burger depends on the C2C flag', async ({ page, header }) => {
    await page.goto('/');
    const menu = await header.openMenu();
    // One calculator entry, no duplicate.
    await expect(menu.getByRole('link', { name: 'Калькулятор' })).toHaveCount(1);
    await expect(menu.getByRole('link', { name: 'Авто в Україні' })).toHaveCount(flags.c2c_enabled ? 1 : 0);
    await expect(menu.getByRole('link', { name: 'Увійти' })).toBeVisible();
    await expect(menu.getByRole('link', { name: 'Реєстрація' })).toBeVisible();
  });

  test('10.18: the burger and menu items are not smaller than 44×44 px', async ({ page, header }) => {
    await page.goto('/');
    const burger = header.burger;
    const bb = await burger.boundingBox();
    expect(bb!.width).toBeGreaterThanOrEqual(44);
    expect(bb!.height).toBeGreaterThanOrEqual(44);
    const menu = await header.openMenu();
    const items = menu.getByRole('link');
    const n = await items.count();
    expect(n).toBeGreaterThan(0);
    // Rounded: the menu slides in, and a moving box is measured with a tiny error (43.99998).
    for (let i = 0; i < n; i++) {
      const box = await items.nth(i).boundingBox();
      expect(Math.round(box!.height)).toBeGreaterThanOrEqual(44);
      expect(Math.round(box!.width)).toBeGreaterThanOrEqual(44);
    }
  });

  test('13.12: the calculator - in the burger at 375 px', async ({ page, header }) => {
    await page.goto('/login');
    const menu = await header.openMenu();
    await menu.getByRole('link', { name: 'Калькулятор' }).click();
    await expect(page).toHaveURL(/\/calculator$/);
  });

  for (const width of [360, 375]) {
    test(`13.6: шапка гостя на ${width} px в один рядок, вхід — з бургера`, async ({ page, header }) => {
      await page.setViewportSize({ width, height: 812 });
      await page.goto('/ua'); // the home page has no header button, so the row is shorter there
      await expectOneRowHeader(page);
      const row = page.getByRole('banner').getByTestId('header-row');
      await expect(row.getByRole('link', { name: 'Увійти' })).toBeHidden();
      const menu = await header.openMenu();
      await menu.getByRole('link', { name: 'Увійти' }).click();
      await expect(page).toHaveURL(/\/login$/);
    });
  }

  test('08-Q4: Esc closes the menu, the «Закрити» button too', async ({ page, header }) => {
    await page.goto('/');
    await header.openMenu();
    const burger = header.burger;
    await page.keyboard.press('Escape');
    await expect(burger).toHaveAttribute('aria-expanded', 'false');
    const menu = await header.openMenu();
    await page.getByRole('dialog').getByRole('button', { name: 'Закрити' }).click();
    await expect(menu).toBeHidden();
    await expect(burger).toHaveAttribute('aria-expanded', 'false');
  });

  const bar = (page: Page) => page.getByTestId('menu-bar');
  const car = (page: Page) => bar(page).locator('img');
  const words = (page: Page) => page.getByTestId('header-row').getByText('forYOU');

  for (const size of [{ width: 320, height: 640 }, { width: 812, height: 375 }]) {
    test(`phone menu ${size.width}×${size.height}: its bar lies on the header, the car takes the place of the words`, async ({ page, header }) => {
      await page.setViewportSize(size);
      await page.goto('/');
      const row = page.getByTestId('header-row');
      await page.evaluate(() => window.scrollTo(0, 10));
      const before = (await row.boundingBox())!;

      await header.openMenu();
      const dialog = page.getByRole('dialog');
      for (const key of ['x', 'y', 'width', 'height'] as const) {
        await expect.poll(async () => Math.abs((await bar(page).boundingBox())![key] - before[key])).toBeLessThanOrEqual(1);
      }
      await expect(car(page)).toBeInViewport({ ratio: 1 });
      for (const target of [dialog.getByRole('button', { name: 'Закрити' }), bar(page).getByRole('link', { name: /AUTO\s*forYOU/ })]) {
        const box = (await target.boundingBox())!;
        expect(box.width).toBeGreaterThanOrEqual(44);
        expect(box.height).toBeGreaterThanOrEqual(44);
      }

      await dialog.getByRole('button', { name: 'Закрити' }).click();
      await expect(dialog).toHaveCount(0);
      await expect(words(page)).toBeInViewport({ ratio: 1 });
      await expect(car(page)).toHaveCount(0);
    });
  }

  test('phone menu: a tap on the dimmed page below a short menu closes it', async ({ page, header }) => {
    await page.setViewportSize({ width: 375, height: 1000 });
    await page.goto('/');
    await header.openMenu();
    await page.mouse.click(180, 990);
    await expect(header.burger).toHaveAttribute('aria-expanded', 'false');
  });

  for (const [motion, duration] of [['reduce', '0s'], ['no-preference', '0.3s']] as const) {
    test(`phone menu, motion ${motion}: transition ${duration}`, async ({ page, header }) => {
      await page.emulateMedia({ reducedMotion: motion });
      await page.goto('/');
      const menu = await header.openMenu();
      await expect(menu).toHaveCSS('transition-duration', duration);
      await expect(page.getByRole('dialog')).toHaveCSS('animation-name', 'none');
    });
  }

  // /listings is not checked: in WAVE-1 lots are disabled (LOTS_ENABLED=false, task 2.8) and return 404.
  for (const path of ['/', '/calculator', '/login', '/register']) {
    test(`23-P43: ${path} на 375 px без горизонтального скролу`, async ({ page }) => {
      await page.setViewportSize(VIEWPORT);
      const resp = await page.goto(path);
      expect(resp?.status()).toBe(200);
      await noHorizontalScroll(page);
    });
  }

  test('23-P43: /ua at 375 px without horizontal scroll (if C2C is on)', async ({ page }) => {
    test.skip(!flags.c2c_enabled, 'C2C вимкнено (E2E_C2C=off)');
    await page.setViewportSize(VIEWPORT);
    await page.goto('/ua');
    await noHorizontalScroll(page);
  });

  test('23-P44: calculator at 375 px - the calculation, the breakdown in its own container', async ({ page, calculatorPage }) => {
    await page.setViewportSize(VIEWPORT);
    await calculatorPage.goto();
    await calculatorPage.price.fill('5000');
    await calculatorPage.engineCc.selectOption('2000');
    await calculatorPage.year.fill('2018');
    await calculatorPage.submit();
    await expect(calculatorPage.row('РАЗОМ')).toBeVisible();
    await expect(page.getByTestId('calc-breakdown-scroll')).toBeVisible();
    await noHorizontalScroll(page);
  });
});

test.describe('Mobile buyer account @mobile', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test.beforeEach(async ({ page }) => {
    await page.setViewportSize(VIEWPORT);
  });

  test('23-P43: the menu has «Кабінет» and «Вийти», without horizontal scroll', async ({ page, header }) => {
    await page.goto('/me');
    await expect(page.getByRole('main').getByText('buyer@e2e.test').first()).toBeVisible();
    await noHorizontalScroll(page);
    const menu = await header.openMenu();
    await expect(menu.getByRole('link', { name: 'Кабінет' })).toBeVisible();
    await expect(menu.getByRole('button', { name: 'Вийти' })).toBeVisible();
    await noHorizontalScroll(page);
  });

  test('13.6: buyer header at 360 px in one row, unread visible from the burger', async ({ page, header }) => {
    await page.route('**/api/v1/notifications/unread-count/', r => r.fulfill({ json: { unread_count: 3 } }));
    await page.setViewportSize({ width: 360, height: 812 });
    await page.goto('/ua');
    await expect(page.getByTestId('menu-unread-dot')).toBeVisible();
    await expectOneRowHeader(page);
    const menu = await header.openMenu();
    await expect(menu.getByRole('link', { name: 'Увійти' })).toHaveCount(0);
    await menu.getByRole('link', { name: /^Сповіщення\s*3$/ }).click();
    await expect(page).toHaveURL(/\/me\/notifications$/);
  });

  for (const width of [320, 360]) {
    test(`9.99: the header of a signed-in person at ${width} px: the photo leads to the cabinet`, async ({ page }) => {
      await page.setViewportSize({ width, height: 812 });
      await page.goto('/ua');
      const link = page.getByRole('banner').getByRole('link', { name: 'Мій кабінет' });
      const box = (await link.boundingBox())!;
      expect(box.width).toBeGreaterThanOrEqual(44);
      expect(box.height).toBeGreaterThanOrEqual(44);
      await expect(link.getByTestId('avatar')).toBeVisible();
      await expectOneRowHeader(page);
      await link.click();
      await expect(page).toHaveURL(/\/me$/);
    });
  }

  test('23-P43: /me/messages — list, thread full width, «← Назад» returns to the list', async ({ page }) => {
    test.skip(!postingOpen(), 'Переписка відкрита лише в повному режимі C2C');
    await page.goto('/me/messages');
    // The seeded Skoda conversation: other specs (c2c-deals) add more threads for buyer.
    const conv = page.getByRole('button', { name: /Користувач.*Skoda Octavia/ });
    await expect(conv).toBeVisible();
    await noHorizontalScroll(page);

    await conv.click();
    await expect(page.getByRole('link', { name: 'Переглянути оголошення →' })).toBeVisible();
    await expect(conv).toBeHidden();
    await noHorizontalScroll(page);

    await page.getByRole('button', { name: '← Назад' }).click();
    await expect(conv).toBeVisible();
    await expect(page.getByRole('link', { name: 'Переглянути оголошення →' })).toBeHidden();
  });

  test('23-P44: /local/new — the photo delete button is visible without hover and deletes the photo', async ({ page }) => {
    test.skip(!postingOpen(), 'Подача відкрита лише в повному режимі C2C');
    await page.goto('/local/new');
    await expect(page.getByRole('heading', { name: 'Подати оголошення' })).toBeVisible();
    await noHorizontalScroll(page);

    const png = Buffer.from(
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==',
      'base64',
    );
    await page.locator('input[type="file"]').setInputFiles({ name: 'e2e.png', mimeType: 'image/png', buffer: png });
    const del = page.getByRole('button', { name: 'Видалити фото' });
    await expect(del).toBeVisible();
    await expect(del).toHaveCSS('opacity', '1');
    const box = await del.boundingBox();
    expect(box!.width).toBeGreaterThanOrEqual(32);
    await del.click();
    await expect(del).toHaveCount(0);
  });

  test('23-P44: /local/new — an empty form is not submitted, fields are within the screen', async ({ page }) => {
    test.skip(!postingOpen(), 'Подача відкрита лише в повному режимі C2C');
    await page.goto('/local/new');
    const make = page.getByPlaceholder('Toyota');
    await expect(make).toBeVisible();
    let posted = false;
    page.on('request', r => { if (r.method() === 'POST' && r.url().includes('/local/listings')) posted = true; });
    // 8.5: the button is active only with both marks - we set them to check exactly the empty fields
    await page.getByRole('checkbox', { name: /правилами/ }).check();
    await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
    await page.locator('form button[type="submit"]').click();
    await expect.poll(() => make.evaluate((el: HTMLInputElement) => el.validity.valueMissing)).toBe(true);
    expect(posted).toBe(false);
    const box = await make.boundingBox();
    expect(box!.x + box!.width).toBeLessThanOrEqual(VIEWPORT.width);
    await noHorizontalScroll(page);
  });
});
