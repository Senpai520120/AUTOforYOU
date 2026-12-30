/**
 * E2E: home page.
 *
 * The block «Свіжі авто» was removed together with the freezing of the lot catalog (task 2.8).
 */
import { test, expect, storageStatePath } from './fixtures';

test.describe('Home page @smoke', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
  });

  test('hero leads to the calculator', async ({ page }) => {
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

  test('13.16: an empty or non-numeric price does not submit the form', async ({ page }) => {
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

  test('13.16: the tab «Купити в Україні» exists only with the catalog and leads to /ua', async ({ page, request }) => {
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

  test('13.4: container tracking is promised only when the delivery module is enabled', async ({ page, request }) => {
    const { shipments_enabled: on } = await (await request.get('/api/v1/site-settings/')).json();
    await expect(page.getByText('Акциз, мито, ПДВ і пенсійний збір.')).toBeVisible();
    await expect(page.getByText('Контейнер відстежується в особистому кабінеті.')).toHaveCount(on ? 1 : 0);
  });

  test('13.3: the «Імпорт» card leads to a page that opens', async ({ page, request }) => {
    const href = await page.getByRole('link', { name: /^Імпорт з аукціонів США/ }).getAttribute('href');
    expect(['/prigon', '/how-it-works', '#how-heading']).toContain(href);
    expect((await request.get(`/${href}`.replace('//', '/'))).status()).toBe(200);
  });

  test('13.12: one link to the calculator in the header, «Реєстрація» is a regular link', async ({ page }) => {
    await page.goto('/login');
    const header = page.getByRole('banner');
    await expect(header.locator('a[href="/calculator"]:visible')).toHaveText('Калькулятор');
    const register = header.getByRole('link', { name: 'Реєстрація' });
    await expect(register).toHaveAttribute('href', '/register');
    await expect(register).not.toHaveClass(/bg-accent/);
  });

  test('13.12: anonymous user without the account menu; header items match the flags', async ({ page, request, header }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    const nav = page.getByRole('navigation', { name: 'Розділи сайту' });
    await expect(header.accountButton).toHaveCount(0);
    await expect(page.getByTestId('header-sell')).toHaveCount(s.c2c_enabled && s.c2c_public_posting_enabled ? 1 : 0);
    await expect(nav.getByRole('link', { name: 'Авто в Україні' })).toHaveCount(s.c2c_enabled ? 1 : 0);
    await expect(nav.getByRole('link', { name: 'Заявки' })).toHaveCount(0);
  });

  test('the block of directions separates import and the local catalog', async ({ page, request }) => {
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

  test('9.75: masters on the home page only with the masters catalog, the request only with the feed', async ({ page, request }) => {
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

  test('«Як це працює» contains four stages in order', async ({ page }) => {
    const steps = page.getByRole('region', { name: 'Пригон авто з аукціонів США: як це працює' }).getByRole('listitem');
    await expect(steps).toHaveCount(4);

    await expect(steps.nth(0)).toContainText('Обираєте лот');
    await expect(steps.nth(1)).toContainText('Рахуєте вартість');
    await expect(steps.nth(2)).toContainText('Викуп і доставка');
    await expect(steps.nth(3)).toContainText('Розмитнення');
  });

  test('13.7: the steps have links to the process page', async ({ page }) => {
    // e2e_seed publishes the steps, so the page exists.
    await page.getByTestId('home-steps-link').click();
    await expect(page).toHaveURL(/\/how-it-works$/);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  });

  test('13.7: the default description names the service, not a marketplace', async ({ page }) => {
    // Pages without their own description (here the 404 page) take it from the root layout.
    await page.goto('/no-such-page');
    const description = page.locator('meta[name="description"]');
    await expect(description).toHaveAttribute('content', /пригон авто/i);
    await expect(description).not.toHaveAttribute('content', /маркетплейс/i);
  });

  test('the cost block lists the items without an extra calculator button', async ({ page }) => {
    const section = page.getByRole('region', { name: 'Скільки коштує пригон і розмитнення авто з США' });
    await expect(section).toBeVisible();

    // Key articles are named without rate and port figures (6.4, 08-C3): figures only in the calculator.
    await expect(section).toContainText('Мито та ПДВ');
    await expect(section).not.toContainText('10%');
    await expect(section).not.toContainText('20%');
    await expect(section).toContainText('Пенсійний збір');

    // One primary action per screen: the calculator button is in the hero, not repeated here.
    await expect(section.getByRole('link')).toHaveCount(0);
    await expect(page.getByRole('main').getByRole('button', { name: 'Порахувати вартість' })).toHaveCount(1);
  });

  test('13.13: footer columns — only with links; a click on Telegram is counted', async ({ page, request }) => {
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

  test('the footer describes both directions, not only the USA', async ({ page }) => {
    const footer = page.getByRole('contentinfo');
    await expect(footer).toContainText('Авто в Україні');
    // Previously here stood «маркетплейс авто з США» — and on the local listings page this looked like someone
    // else's footer.
    await expect(footer).not.toContainText('маркетплейс авто з США');
  });
});

test.describe('13.19: cabinet teaser, guest', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('guest sees registration, without a request for other people\'s calculations', async ({ page }) => {
    const calls: string[] = [];
    page.on('request', r => { if (r.url().includes('/me/calculations/')) calls.push(r.url()); });
    await page.goto('/');
    const teaser = page.getByTestId('home-cabinet-teaser');
    await expect(teaser.getByRole('heading', { name: 'З акаунтом нові розрахунки та заявки зберігаються в кабінеті' })).toBeVisible();
    await expect(teaser.getByRole('link')).toHaveAttribute('href', '/register');
    expect(calls).toEqual([]);
  });
});

test.describe('13.19: cabinet teaser, buyer', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('logged-in user sees «Продовжити» and a link to their calculations', async ({ page }) => {
    await page.goto('/');
    const teaser = page.getByTestId('home-cabinet-teaser');
    await expect(teaser.getByRole('heading', { name: 'Продовжити' })).toBeVisible();
    await expect(teaser.getByRole('link', { name: 'Мої розрахунки' })).toHaveAttribute('href', '/me/calculations');
  });
});

test.describe('13.22: Viber', () => {
  test('the link is shown only when the field is filled; a click sends viber_click', async ({ page, request }) => {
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

test.describe('13.17: figures and a calculation example', () => {
  test('the example is shown only with a published model, the sums are the same as on its page', async ({ page, request }) => {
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

test.describe('13.27: FAQ and terms next to the form', () => {
  test('blocks appear only with data from the admin', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    const { faq } = await (await request.get('/api/v1/content/how-it-works/')).json();
    await page.goto('/');
    await expect(page.getByTestId('home-faq')).toHaveCount(faq.length ? 1 : 0);
    const terms = page.getByTestId('home-lead-terms');
    const filled = !!(s.lead_response_hours || s.lead_next_steps?.trim() || s.partner_service_note?.trim());
    await expect(terms).toHaveCount(filled ? 1 : 0);
  });
});
