/**
 * E2E: task 10.36 items 1, 17 — field errors after blur, cleared on the fix; password rules visible up front.
 */
import { test, expect } from './fixtures';
import { registerViaApi } from './helpers/captcha';
import { fillCalcForm } from './helpers/calc-form';

test.use({ storageState: { cookies: [], origins: [] } });

test.describe('10.36 forms', () => {
  test('email error waits for blur and clears on the first valid keystroke', async ({ page }) => {
    await page.goto('/login');
    const email = page.getByLabel('Email');
    const error = page.getByTestId('email-error');

    await email.pressSequentially('user.example.com');
    // While typing: field is invalid natively, but no message yet.
    expect(await email.evaluate((el: HTMLInputElement) => el.validity.typeMismatch)).toBe(true);
    await expect(error).toHaveCount(0);

    await email.blur();
    await expect(error).toHaveText('Не вистачає @ в адресі');
    await expect(email).toHaveAttribute('aria-invalid', 'true');

    // Fix without leaving the field: message goes away at once.
    await email.fill('user@example.com');
    await expect(email).toBeFocused();
    await expect(error).toHaveCount(0);
  });

  test('register shows password rules before typing and ticks them off', async ({ page }) => {
    await page.goto('/register');
    const rules = page.getByTestId('password-rules');
    await expect(rules.locator('[data-ok="false"]')).toHaveCount(3);

    await page.getByLabel('Пароль', { exact: true }).fill('12345678');
    await expect(rules.locator('[data-rule="length"]')).toHaveAttribute('data-ok', 'true');
    await expect(rules.locator('[data-rule="not-numeric"]')).toHaveAttribute('data-ok', 'false');

    await page.getByLabel('Пароль', { exact: true }).fill('Kolo-4821x');
    await page.getByLabel('Підтвердити пароль').fill('Kolo-4821y');
    await page.getByLabel('Підтвердити пароль').blur();
    await expect(page.getByTestId('password2-error')).toHaveText('Паролі не збігаються');
    await expect(rules.locator('[data-rule="match"]')).toHaveAttribute('data-ok', 'false');

    await page.getByLabel('Підтвердити пароль').fill('Kolo-4821x');
    await expect(page.getByTestId('password2-error')).toHaveCount(0);
    await expect(rules.locator('[data-ok="true"]')).toHaveCount(3);
  });
});

test.describe('10.36 navigation', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => window.localStorage.setItem('cookie_consent', 'necessary'));
  });

  test('active section has a filled glyph, the others are outlined', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto('/ua');
    const nav = page.getByRole('navigation', { name: 'Розділи сайту' });
    const bg = (name: string) => nav.getByRole('link', { name }).getByTestId('icon-nav-glyph')
      .evaluate(el => getComputedStyle(el).backgroundColor);
    await expect(nav.getByRole('link', { name: 'Каталог Україна' })).toHaveAttribute('aria-current', 'page');
    // Filled = opaque background; outlined = transparent.
    await expect.poll(() => bg('Каталог Україна')).not.toBe('rgba(0, 0, 0, 0)');
    const others = nav.getByRole('link').filter({ hasNot: page.locator('[aria-current]') });
    const n = await others.count();
    for (let i = 0; i < n; i++) {
      expect(await others.nth(i).getByTestId('icon-nav-glyph')
        .evaluate(el => getComputedStyle(el).backgroundColor)).toBe('rgba(0, 0, 0, 0)');
    }
  });

  test('@mobile menu is one column with captioned groups', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto('/');
    const burger = page.getByRole('button', { name: 'Меню' });
    await expect(async () => {
      if ((await burger.getAttribute('aria-expanded')) !== 'true') await burger.click();
      await expect(burger).toHaveAttribute('aria-expanded', 'true', { timeout: 500 });
    }).toPass();
    const menu = page.getByRole('navigation', { name: 'Мобільне меню' });
    await expect(menu.getByRole('group', { name: 'Кабінет' })).toBeVisible();
    await expect(menu.getByRole('group', { name: 'Інформація' })).toBeVisible();
    // One column: every link starts at the same x and none carries an icon.
    const xs = await menu.getByRole('link').evaluateAll(els => els.map(e => Math.round(e.getBoundingClientRect().left)));
    expect(new Set(xs).size).toBe(1);
    await expect(menu.locator('a svg')).toHaveCount(0);
  });
});

test.describe('10.36 empty states', () => {
  test('a new user sees a next step on empty leads and notifications', async ({ page, request, uniqueEmail }) => {
    const password = process.env.E2E_PASSWORD;
    if (!password) throw new Error('E2E_PASSWORD не задано.');
    await page.addInitScript(() => window.localStorage.setItem('cookie_consent', 'necessary'));
    await registerViaApi(request, uniqueEmail, password);
    await page.goto('/login');
    await page.locator('input[type="email"]').fill(uniqueEmail);
    await page.locator('input[type="password"]').fill(password);
    await page.getByRole('button', { name: 'Увійти' }).click();
    await expect(page).toHaveURL(/\/me$/);

    await page.goto('/me/leads');
    await expect(page.getByText('Заявок ще немає')).toBeVisible();
    await expect(page.getByRole('main').getByRole('link', { name: 'Порахувати вартість' })).toHaveAttribute('href', '/calculator');

    await page.goto('/me/notifications');
    await expect(page.getByText('Немає сповіщень')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Зберегти пошук у каталозі' })).toHaveAttribute('href', '/ua');
  });
});

test.describe('10.36 term hints', () => {
  test('customs terms explain themselves in place, without navigation', async ({ page }) => {
    await page.addInitScript(() => window.localStorage.setItem('cookie_consent', 'necessary'));
    await page.goto('/calculator');
    await fillCalcForm(page);
    await page.getByRole('button', { name: 'Розрахувати' }).click();
    await expect(page.getByTestId('calc-total-usd')).toBeVisible();

    const excise = page.getByTestId('term-excise');
    const text = excise.getByText(/^Акциз — податок/);
    await expect(text).toBeHidden();
    const url = page.url();
    await excise.getByRole('button').or(excise.locator('summary')).first().click();
    await expect(text).toBeVisible();
    expect(page.url()).toBe(url);
    for (const t of ['duty', 'vat', 'pension']) await expect(page.getByTestId(`term-${t}`)).toHaveCount(1);
  });
});
