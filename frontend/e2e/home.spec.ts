/**
 * E2E: головна сторінка.
 *
 * Блок «Свіжі авто» прибрано разом із заморозкою каталогу лотів (задача 2.8).
 */
import { test, expect } from './fixtures';

test.describe('Головна сторінка @smoke', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
  });

  test('hero веде в калькулятор', async ({ page }) => {
    await expect(page.getByRole('heading', { name: 'Пригон авто з США під ключ в Україну' })).toBeVisible();

    const calc = page.getByRole('link', { name: 'Порахувати вартість' });
    await expect(calc).toBeVisible();
    await calc.click();
    await expect(page).toHaveURL(/\/calculator$/);
  });

  test('13.4: відстеження контейнера обіцяємо лише при ввімкненому модулі доставки', async ({ page, request }) => {
    const { shipments_enabled: on } = await (await request.get('/api/v1/site-settings/')).json();
    await expect(page.getByText('Акциз, мито, ПДВ і пенсійний збір.')).toBeVisible();
    await expect(page.getByText('Контейнер відстежується в особистому кабінеті.')).toHaveCount(on ? 1 : 0);
  });

  test('13.3: картка «Імпорт» веде на сторінку, що відкривається', async ({ page, request }) => {
    const href = await page.getByRole('link', { name: /^Імпорт з аукціонів США/ }).getAttribute('href');
    expect(['/prigon', '/how-it-works', '#how-heading']).toContain(href);
    expect((await request.get(`/${href}`.replace('//', '/'))).status()).toBe(200);
  });

  test('10.18: головна кнопка шапки — «Порахувати» → /calculator, «Реєстрація» — звичайне посилання', async ({ page }) => {
    const header = page.getByRole('banner');
    // One calculator action per view: on the home page it is the hero button only.
    await expect(header.getByTestId('header-primary-cta')).toHaveCount(0);
    await expect(page.getByRole('main').locator('a[href="/calculator"]')).toHaveCount(1);
    await page.goto('/login');
    const cta = header.getByTestId('header-primary-cta');
    await expect(cta).toHaveText('Порахувати');
    await expect(cta).toHaveAttribute('href', '/calculator');
    const register = header.getByRole('link', { name: 'Реєстрація' });
    await expect(register).toHaveAttribute('href', '/register');
    await expect(register).not.toHaveClass(/bg-accent/);
    await cta.click();
    await expect(page).toHaveURL(/\/calculator$/);
  });

  test('блок «Два напрямки» розводить імпорт і локальний каталог', async ({ page }) => {
    const section = page.getByRole('region', { name: 'Два напрямки' });
    await expect(section).toBeVisible();

    // Calculator CTAs live in the hero and the header; the import card leads to the models (or the process page).
    await expect(section.getByRole('link', { name: /Імпорт з аукціонів США/ })).toHaveAttribute(
      'href',
      /^\/(prigon|how-it-works)$/,
    );
    await expect(section.getByRole('link', { name: /Каталог Україна/ })).toHaveAttribute('href', '/ua');
  });

  test('«Як це працює» містить чотири етапи по порядку', async ({ page }) => {
    const steps = page.getByRole('region', { name: 'Пригон авто з аукціонів США: як це працює' }).getByRole('listitem');
    await expect(steps).toHaveCount(4);

    await expect(steps.nth(0)).toContainText('Обираєте лот');
    await expect(steps.nth(1)).toContainText('Рахуєте вартість');
    await expect(steps.nth(2)).toContainText('Викуп і доставка');
    await expect(steps.nth(3)).toContainText('Розмитнення');
  });

  test('13.7: з кроків є посилання на сторінку процесу', async ({ page }) => {
    // e2e_seed publishes the steps, so the page exists.
    await page.getByTestId('home-steps-link').click();
    await expect(page).toHaveURL(/\/how-it-works$/);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  });

  test('13.7: опис за замовчуванням називає послугу, а не маркетплейс', async ({ page }) => {
    // Pages without their own description (here the 404 page) take it from the root layout.
    await page.goto('/no-such-page');
    const description = page.locator('meta[name="description"]');
    await expect(description).toHaveAttribute('content', /пригон авто/i);
    await expect(description).not.toHaveAttribute('content', /маркетплейс/i);
  });

  test('блок вартості перелічує статті без зайвої кнопки калькулятора', async ({ page }) => {
    const section = page.getByRole('region', { name: 'Скільки коштує пригон і розмитнення авто з США' });
    await expect(section).toBeVisible();

    // Ключові статті названі без цифр ставок і портів (6.4, 08-C3): цифри — тільки в калькуляторі.
    await expect(section).toContainText('Мито та ПДВ');
    await expect(section).not.toContainText('10%');
    await expect(section).not.toContainText('20%');
    await expect(section).toContainText('Пенсійний збір');

    // One primary action per screen: the calculator button is in the hero, not repeated here.
    await expect(section.getByRole('link')).toHaveCount(0);
    await expect(page.getByRole('main').getByRole('link', { name: 'Порахувати вартість' })).toHaveCount(1);
  });

  test('13.13: колонки футера — лише з посиланнями; клік по Telegram рахується', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    const footer = page.getByRole('contentinfo');
    const buyers = footer.getByRole('navigation', { name: 'Покупцям' });
    await expect(buyers.getByRole('link', { name: 'Калькулятор вартості' })).toHaveAttribute('href', '/calculator');
    await expect(footer.getByRole('navigation', { name: 'Продавцям' }).getByRole('link')).toHaveAttribute('href', '/sell');
    await expect(footer.getByRole('navigation', { name: 'Дилерам' })).toHaveCount(s.dealers_enabled ? 1 : 0);
    for (const column of await footer.getByTestId('footer-column').all()) {
      expect(await column.getByRole('link').count()).toBeGreaterThan(0);
    }
    await page.context().route('https://t.me/**', r => r.abort());
    const metric = page.waitForRequest(r => r.url().includes('/metrics/') && (r.postData() ?? '').includes('telegram_click'));
    await footer.getByTestId('footer-telegram-channel').click();
    await metric;
  });

  test('футер описує обидва напрямки, а не тільки США', async ({ page }) => {
    const footer = page.getByRole('contentinfo');
    await expect(footer).toContainText('Каталог Україна');
    // Раніше тут стояло «маркетплейс авто з США» — і на сторінці локальних
    // оголошень це виглядало як чужий футер.
    await expect(footer).not.toContainText('маркетплейс авто з США');
  });
});
