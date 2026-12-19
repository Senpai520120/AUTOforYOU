/**
 * E2E: головна сторінка.
 *
 * Блок «Свіжі авто» прибрано разом із заморозкою каталогу лотів (задача 2.8).
 */
import { test, expect } from '@playwright/test';

test.describe('Головна сторінка @smoke', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      window.localStorage.setItem('cookie_consent', 'necessary');
    });
    await page.goto('/');
  });

  test('hero веде в калькулятор', async ({ page }) => {
    await expect(page.getByRole('heading', { name: 'Пригон авто з США під ключ в Україну' })).toBeVisible();

    const calc = page.getByRole('link', { name: 'Порахувати вартість' });
    await expect(calc).toBeVisible();
    await calc.click();
    await expect(page).toHaveURL(/\/calculator$/);
  });

  test('10.18: головна кнопка шапки — «Порахувати» → /calculator, «Реєстрація» — звичайне посилання', async ({ page }) => {
    const header = page.getByRole('banner');
    const cta = header.getByTestId('header-primary-cta');
    await expect(cta).toHaveText('Порахувати');
    await expect(cta).toHaveAttribute('href', '/calculator');
    const register = header.getByRole('link', { name: 'Реєстрація' });
    await expect(register).toHaveAttribute('href', '/register');
    await expect(register).not.toHaveClass(/bg-accent/);
    await cta.click();
    await expect(page).toHaveURL(/\/calculator$/);
  });

  test('13.2: у шапці на 1280 px рівно одне видиме посилання на /calculator', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const links = page.getByRole('banner').locator('a[href="/calculator"]');
    await expect(links.first()).toBeVisible();
    // Лічильник, а не клас: прихований пункт бургера (md:hidden) у рахунок видимих не входить.
    const visible = await links.evaluateAll(
      (els) => els.filter((e) => (e as HTMLElement).getClientRects().length > 0).length,
    );
    expect(visible).toBe(1);
  });

  test('блок «Два напрямки» розводить імпорт і локальний каталог', async ({ page }) => {
    const section = page.getByRole('region', { name: 'Два напрямки' });
    await expect(section).toBeVisible();

    // 13.3: картка імпорту веде на /prigon (є лендинги) → /how-it-works (є кроки) → якір на цій сторінці.
    // Ту саму ознаку дає підвал: його пункти показуються за тими самими даними.
    const hasPrigon = (await page.getByTestId('footer-link-prigon').count()) > 0;
    const hasSteps = (await page.getByRole('contentinfo').getByRole('link', { name: 'Як працює пригон' }).count()) > 0;
    const expected = hasPrigon ? '/prigon' : hasSteps ? '/how-it-works' : '#how-heading';
    await expect(section.getByRole('link', { name: /Імпорт з аукціонів США/ })).toHaveAttribute('href', expected);
    if (expected === '#how-heading') await expect(page.locator('#how-heading')).toHaveCount(1);
    await expect(section.getByRole('link', { name: /Каталог Україна/ })).toHaveAttribute('href', '/ua');
  });

  test('13.3: у main не більше двох посилань на /calculator', async ({ page }) => {
    await expect(page.getByRole('main').getByRole('link', { name: 'Порахувати вартість' })).toBeVisible();
    const count = await page.getByRole('main').locator('a[href="/calculator"]').count();
    expect(count).toBeLessThanOrEqual(2);
  });

  test('«Як це працює» містить чотири етапи по порядку', async ({ page }) => {
    const steps = page.getByRole('region', { name: 'Як це працює' }).getByRole('listitem');
    await expect(steps).toHaveCount(4);

    await expect(steps.nth(0)).toContainText('Обираєте лот');
    await expect(steps.nth(1)).toContainText('Рахуєте вартість');
    await expect(steps.nth(2)).toContainText('Викуп і доставка');
    await expect(steps.nth(3)).toContainText('Розмитнення');
  });

  test('блок вартості перелічує статті і веде в калькулятор', async ({ page }) => {
    const section = page.getByRole('region', { name: 'Що входить у розрахунок' });
    await expect(section).toBeVisible();

    // Ключові статті названі без цифр ставок і портів (6.4, 08-C3): цифри — тільки в калькуляторі.
    await expect(section).toContainText('Мито та ПДВ');
    await expect(section).not.toContainText('10%');
    await expect(section).not.toContainText('20%');
    await expect(section).toContainText('Пенсійний збір');

    await section.getByRole('link', { name: 'Відкрити калькулятор' }).click();
    await expect(page).toHaveURL(/\/calculator$/);
  });

  test('футер описує обидва напрямки, а не тільки США', async ({ page }) => {
    const footer = page.getByRole('contentinfo');
    await expect(footer).toContainText('Каталог Україна');
    // Раніше тут стояло «маркетплейс авто з США» — і на сторінці локальних
    // оголошень це виглядало як чужий футер.
    await expect(footer).not.toContainText('маркетплейс авто з США');
  });
});
