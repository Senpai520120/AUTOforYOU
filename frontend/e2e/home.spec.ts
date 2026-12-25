/**
 * E2E: головна сторінка.
 *
 * Блок «Свіжі авто» прибрано разом із заморозкою каталогу лотів (задача 2.8).
 */
import { test, expect, storageStatePath } from './fixtures';

test.describe('Головна сторінка @smoke', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
  });

  test('hero веде в калькулятор', async ({ page }) => {
    await expect(page.getByRole('heading', { name: 'Пригон авто з США під ключ в Україну' })).toBeVisible();

    const form = page.getByTestId('hero-import-form');
    const price = form.getByLabel('Ціна лоту, $');
    await price.fill('8 500');
    await form.getByLabel('Об’єм двигуна, л').selectOption('2000');
    await form.getByLabel('Рік випуску').fill('2019');
    await form.getByRole('button', { name: 'Порахувати вартість' }).click();
    await expect(page).toHaveURL(/\/calculator\?auction_price_usd=8500/);
    await expect(page.locator('#auction_price_usd')).toHaveValue('8500');
    await expect(page.locator('#engine_cc')).toHaveValue('2000');
  });

  test('13.16: порожня чи нечислова ціна не відправляє форму', async ({ page }) => {
    const price = page.getByTestId('hero-import-form').getByLabel('Ціна лоту, $');
    const submit = page.getByRole('button', { name: 'Порахувати вартість' });
    await submit.click();
    expect(await price.evaluate((el: HTMLInputElement) => el.validity.valueMissing)).toBe(true);
    await expect(page.getByTestId('hero-import-form').getByText('Вкажіть ціну аукціону ($).')).toBeVisible();
    await price.pressSequentially('abc');
    await submit.click();
    expect(await price.evaluate((el: HTMLInputElement) => el.validity.valid)).toBe(false);
    await expect(page).toHaveURL(/\/$/);
  });

  test('13.16: вкладка «Купити в Україні» є лише з каталогом і веде на /ua', async ({ page, request }) => {
    const { c2c_enabled } = await (await request.get('/api/v1/site-settings/')).json();
    const tab = page.getByRole('tab', { name: 'Купити в Україні' });
    await expect(tab).toHaveCount(c2c_enabled ? 1 : 0);
    if (!c2c_enabled) return;
    await expect(async () => {
      await tab.click();
      await expect(tab).toHaveAttribute('aria-selected', 'true', { timeout: 500 });
    }).toPass();
    await page.getByLabel('Марка').fill('Skoda');
    await page.getByRole('button', { name: 'Знайти авто' }).click();
    await expect(page).toHaveURL(/\/ua\?make=Skoda/);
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

  test('13.12: у шапці одне посилання на калькулятор, «Реєстрація» — звичайне посилання', async ({ page }) => {
    await page.goto('/login');
    const header = page.getByRole('banner');
    await expect(header.locator('a[href="/calculator"]:visible')).toHaveText('Калькулятор');
    const register = header.getByRole('link', { name: 'Реєстрація' });
    await expect(register).toHaveAttribute('href', '/register');
    await expect(register).not.toHaveClass(/bg-accent/);
  });

  test('13.12: аноним без меню акаунта; пункти шапки відповідають прапорцям', async ({ page, request, header }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    const nav = page.getByRole('navigation', { name: 'Розділи сайту' });
    await expect(header.accountButton).toHaveCount(0);
    await expect(page.getByTestId('header-sell')).toHaveCount(s.c2c_enabled && s.c2c_public_posting_enabled ? 1 : 0);
    await expect(nav.getByRole('link', { name: 'Авто в Україні' })).toHaveCount(s.c2c_enabled ? 1 : 0);
    await expect(nav.getByRole('link', { name: 'Заявки' })).toHaveCount(0);
  });

  test('блок напрямків розводить імпорт і локальний каталог', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    const section = page.getByRole('region', { name: s.services_enabled ? 'З чого почати' : 'Два напрямки' });
    await expect(section).toBeVisible();

    // Calculator CTAs live in the hero and the header; the import card leads to the models (or the process page).
    await expect(section.getByRole('link', { name: /Імпорт з аукціонів США/ })).toHaveAttribute(
      'href',
      /^\/(prigon|how-it-works)$/,
    );
    await expect(section.getByRole('link', { name: /Авто в Україні/ })).toHaveAttribute('href', '/ua');
  });

  test('9.75: майстри на головній є лише з каталогом майстрів, заявка — лише зі стрічкою', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    const card = page.getByTestId('home-masters');
    await expect(card).toHaveCount(s.services_enabled ? 1 : 0);
    if (!s.services_enabled) return;
    await expect(card.getByRole('link', { name: 'Майстри та автопослуги' })).toHaveAttribute('href', '/services');
    const publish = card.getByRole('link', { name: 'Опублікувати заявку' });
    await expect(publish).toHaveCount(s.service_feed_enabled ? 1 : 0);
    if (!s.service_feed_enabled) return;
    // Trial click: fails if the stretched title link covers the button.
    await expect(publish).toHaveAttribute('href', '/services/request');
    await publish.click({ trial: true });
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
    await expect(page.getByRole('main').getByRole('button', { name: 'Порахувати вартість' })).toHaveCount(1);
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
    await expect(footer).toContainText('Авто в Україні');
    // Раніше тут стояло «маркетплейс авто з США» — і на сторінці локальних
    // оголошень це виглядало як чужий футер.
    await expect(footer).not.toContainText('маркетплейс авто з США');
  });
});

test.describe('13.19: тизер кабінету, гість', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('гостю — реєстрація, без запиту чужих розрахунків', async ({ page }) => {
    const calls: string[] = [];
    page.on('request', r => { if (r.url().includes('/me/calculations/')) calls.push(r.url()); });
    await page.goto('/');
    const teaser = page.getByTestId('home-cabinet-teaser');
    await expect(teaser.getByRole('heading', { name: 'Збережемо розрахунок і статус заявки' })).toBeVisible();
    await expect(teaser.getByRole('link')).toHaveAttribute('href', '/register');
    expect(calls).toEqual([]);
  });
});

test.describe('13.19: тизер кабінету, покупець', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('вошедшому — «Продовжити» і посилання на його розрахунки', async ({ page }) => {
    await page.goto('/');
    const teaser = page.getByTestId('home-cabinet-teaser');
    await expect(teaser.getByRole('heading', { name: 'Продовжити' })).toBeVisible();
    await expect(teaser.getByRole('link', { name: 'Мої розрахунки' })).toHaveAttribute('href', '/me/calculations');
  });
});

test.describe('13.22: Viber', () => {
  test('посилання є лише при заповненому полі; клік шле viber_click', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    await page.goto('/');
    const link = page.getByRole('contentinfo').getByTestId('viber-link');
    await expect(link).toHaveCount(s.viber_url ? 1 : 0);
    if (!s.viber_url) return;
    await expect(link).toHaveAttribute('href', s.viber_url);
    const metric = page.waitForRequest(r => r.url().includes('/metrics/') && (r.postData() ?? '').includes('viber_click'));
    await link.click();
    await metric;
  });
});

test.describe('13.17: цифри та приклад розрахунку', () => {
  test('приклад є лише з опублікованою моделлю, суми ті самі, що на її сторінці', async ({ page, request }) => {
    const { results } = await (await request.get('/api/v1/landings/')).json();
    await page.goto('/');
    const example = page.getByTestId('home-calc-example');
    await expect(example).toHaveCount(results.length ? 1 : 0);
    await expect(page.getByTestId('home-numbers')).toContainText('Курс НБУ');
    if (!results.length) return;
    const total = await example.getByTestId('landing-total-usd').innerText();
    const item = results.find((l: { is_home_example?: boolean }) => l.is_home_example) ?? results[0];
    await page.goto(`/prigon/${item.slug}`);
    await expect(page.getByTestId('landing-total-usd')).toHaveText(total);
  });
});

test.describe('13.27: FAQ та умови біля форми', () => {
  test('блоки є лише з даними з адмінки', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    const { faq } = await (await request.get('/api/v1/content/how-it-works/')).json();
    await page.goto('/');
    await expect(page.getByTestId('home-faq')).toHaveCount(faq.length ? 1 : 0);
    const terms = page.getByTestId('home-lead-terms');
    const filled = !!(s.lead_response_hours || s.lead_next_steps?.trim() || s.partner_service_note?.trim());
    await expect(terms).toHaveCount(filled ? 1 : 0);
  });
});
