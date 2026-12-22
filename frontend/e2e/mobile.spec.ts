/**
 * E2E: мобільний smoke (mobile-chrome та mobile-safari, див. playwright.config.ts).
 * 23-P43 (навігація, повідомлення, відсутність горизонтального скролу) та 23-P44 (форми) — задача 6.1.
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
  await expect(page.getByTestId('header-primary-cta')).toBeVisible();
  expect((await page.getByTestId('header-row').boundingBox())!.height).toBeLessThan(80);
  await noHorizontalScroll(page);
}

const postingOpen = () => flags.c2c_enabled && flags.c2c_public_posting_enabled;

test.describe('Мобільний smoke @mobile', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  for (const [path, heading] of [
    ['/', 'Пригон авто з США під ключ в Україну'],
    ['/ua', 'Каталог Україна'],
    ['/calculator', 'Калькулятор вартості «під ключ»'],
  ] as const) {
    test(`${path} відкривається, h1 видно`, async ({ page }) => {
      const resp = await page.goto(path);
      expect(resp?.status()).toBe(200);
      await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
    });
  }

  test('розрахунок у калькуляторі проходить', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    await calculatorPage.price.fill('5000');
    await calculatorPage.engineCc.fill('2000');
    await calculatorPage.year.fill('2018');
    await calculatorPage.submit();

    await expect(page.getByRole('heading', { name: 'Деталізація вартості «під ключ»' })).toBeVisible();
    const total = calculatorPage.row('РАЗОМ');
    await expect(total).toBeVisible();
    await expect(total).not.toContainText('—');
  });

  test('вхід на мобільному → /me', async ({ page, loginPage }) => {
    await loginPage.goto();
    await loginPage.login('buyer@e2e.test');

    await expect(page).toHaveURL(/\/me$/);
    await expect(page.getByText('buyer@e2e.test').first()).toBeVisible();
  });

  test('невірний пароль на мобільному → повідомлення, лишаємось на /login', async ({ page, loginPage }) => {
    await loginPage.goto();
    await loginPage.login('buyer@e2e.test', 'definitely-wrong-password');

    await expect(loginPage.wrongCredentials).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });

  test('08-Q4: бургер → «Каталог Україна» веде на сторінку, меню закривається', async ({ page, header }) => {
    test.skip(!flags.c2c_enabled, 'C2C вимкнено: пункту каталогу немає');
    await page.goto('/');
    const menu = await header.openMenu();
    await menu.getByRole('link', { name: 'Каталог Україна' }).click();
    await expect(page).toHaveURL(/\/ua$/);
    await expect(header.burger).toHaveAttribute('aria-expanded', 'false');
  });

  test('08-Q4: пункт «Каталог Україна» у бургері залежить від прапорця C2C', async ({ page, header }) => {
    await page.goto('/');
    const menu = await header.openMenu();
    // The calculator is the header's primary button, not a duplicate menu item.
    await expect(menu.getByRole('link', { name: 'Калькулятор' })).toHaveCount(0);
    await expect(menu.getByRole('link', { name: 'Каталог Україна' })).toHaveCount(flags.c2c_enabled ? 1 : 0);
    await expect(menu.getByRole('link', { name: 'Увійти' })).toBeVisible();
    await expect(menu.getByRole('link', { name: 'Реєстрація' })).toBeVisible();
  });

  test('10.18: бургер і пункти меню не менші за 44×44 px', async ({ page, header }) => {
    await page.goto('/');
    const burger = header.burger;
    const bb = await burger.boundingBox();
    expect(bb!.width).toBeGreaterThanOrEqual(44);
    expect(bb!.height).toBeGreaterThanOrEqual(44);
    const menu = await header.openMenu();
    const items = menu.getByRole('link');
    const n = await items.count();
    expect(n).toBeGreaterThan(0);
    for (let i = 0; i < n; i++) {
      const box = await items.nth(i).boundingBox();
      expect(box!.height).toBeGreaterThanOrEqual(44);
      expect(box!.width).toBeGreaterThanOrEqual(44);
    }
  });

  test('10.18: головна кнопка шапки «Порахувати» поміщається на 375px і веде на /calculator', async ({ page }) => {
    await page.goto('/login'); // on the home page the hero carries this action instead
    const cta = page.getByTestId('header-primary-cta');
    await expect(cta).toBeVisible();
    const box = await cta.boundingBox();
    expect(box!.height).toBeGreaterThanOrEqual(44);
    await noHorizontalScroll(page);
    await cta.click();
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

  test('08-Q4: Esc закриває меню, повторне натискання теж', async ({ page, header }) => {
    await page.goto('/');
    await header.openMenu();
    const burger = header.burger;
    await page.keyboard.press('Escape');
    await expect(burger).toHaveAttribute('aria-expanded', 'false');
    await header.openMenu();
    await burger.click();
    await expect(burger).toHaveAttribute('aria-expanded', 'false');
  });

  // /listings не перевіряємо: на ВОЛНІ-1 лоти вимкнені (LOTS_ENABLED=false, задача 2.8) і віддають 404.
  for (const path of ['/', '/calculator', '/login', '/register']) {
    test(`23-P43: ${path} на 375 px без горизонтального скролу`, async ({ page }) => {
      await page.setViewportSize(VIEWPORT);
      const resp = await page.goto(path);
      expect(resp?.status()).toBe(200);
      await noHorizontalScroll(page);
    });
  }

  test('23-P43: /ua на 375 px без горизонтального скролу (якщо C2C увімкнено)', async ({ page }) => {
    test.skip(!flags.c2c_enabled, 'C2C вимкнено (E2E_C2C=off)');
    await page.setViewportSize(VIEWPORT);
    await page.goto('/ua');
    await noHorizontalScroll(page);
  });

  test('23-P44: калькулятор на 375 px — розрахунок, розбивка у власному контейнері', async ({ page, calculatorPage }) => {
    await page.setViewportSize(VIEWPORT);
    await calculatorPage.goto();
    await calculatorPage.price.fill('5000');
    await calculatorPage.engineCc.fill('2000');
    await calculatorPage.year.fill('2018');
    await calculatorPage.submit();
    await expect(calculatorPage.row('РАЗОМ')).toBeVisible();
    await expect(page.getByTestId('calc-breakdown-scroll')).toBeVisible();
    await noHorizontalScroll(page);
  });
});

test.describe('Мобільний кабінет buyer @mobile', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test.beforeEach(async ({ page }) => {
    await page.setViewportSize(VIEWPORT);
  });

  test('23-P43: у меню є «Кабінет» і «Вийти», без горизонтального скролу', async ({ page, header }) => {
    await page.goto('/me');
    await expect(page.getByText('buyer@e2e.test').first()).toBeVisible();
    await noHorizontalScroll(page);
    const menu = await header.openMenu();
    await expect(menu.getByRole('link', { name: 'Кабінет' })).toBeVisible();
    await expect(menu.getByRole('button', { name: 'Вийти' })).toBeVisible();
    await noHorizontalScroll(page);
  });

  test('13.6: шапка покупця на 360 px в один рядок, непрочитані видно з бургера', async ({ page, header }) => {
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

  test('23-P43: /me/messages — список, тред на всю ширину, «← Діалоги» повертає до списку', async ({ page }) => {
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

    await page.getByRole('button', { name: '← Діалоги' }).click();
    await expect(conv).toBeVisible();
    await expect(page.getByRole('link', { name: 'Переглянути оголошення →' })).toBeHidden();
  });

  test('23-P44: /local/new — кнопка видалення фото видна без hover і видаляє фото', async ({ page }) => {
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

  test('23-P44: /local/new — порожня форма не відправляється, поля в межах екрана', async ({ page }) => {
    test.skip(!postingOpen(), 'Подача відкрита лише в повному режимі C2C');
    await page.goto('/local/new');
    const make = page.getByPlaceholder('Toyota');
    await expect(make).toBeVisible();
    let posted = false;
    page.on('request', r => { if (r.method() === 'POST' && r.url().includes('/local/listings')) posted = true; });
    // 8.5: кнопка активна лише з обома відмітками — ставимо їх, щоб перевірити саме порожні поля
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
