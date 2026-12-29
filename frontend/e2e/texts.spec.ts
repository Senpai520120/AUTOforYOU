/**
 * E2E: texts and contacts from settings, the single Ukrainian language (task 6.4).
 *
 * Server pages (/rules, /refund, footer, home) take data from the API on the Next server, so
 * page.route does not intercept them: values are compared with the response of the same API (request),
 * and states that need another .env (PAYMENTS_ENABLED=false) or empty settings are test.fixme with a link to
 * the task.
 * Client requests (/me/telegram) are emulated via page.route.
 */
import { test, expect, storageStatePath } from './fixtures';
import { ONE_LOOK, PAGE_CACHE } from './helpers/timeouts';

const API = process.env.E2E_API_URL ?? 'http://localhost';
const RU = /[ыэъё]/;

test.describe('Guest: contacts and settings', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('success: the footer shows the phone, email and address from the settings (e2e seed)', async ({ page }) => {
    // The footer caches settings for 60 s: if «/» was opened before e2e_seed (stack readiness check),
    // the first minute may return empty details - we reload until the cache updates.
    test.setTimeout(120_000);
    const requisites = page.getByTestId('footer-requisites');
    await expect(async () => {
      await page.goto('/');
      await expect(requisites).toContainText('+380500000000', ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await expect(requisites).toContainText('support@e2e.test');
    await expect(requisites).toContainText('вул. Тестова, 1');
  });

  test('bypass: the footer has no placeholders «[… — заповнити]»', async ({ page }) => {
    await page.goto('/');
    const footer = page.locator('footer');
    await expect(footer).toContainText('AUTOforYOU');
    const text = await footer.innerText();
    expect(text).not.toContain('заповнити');
    expect(text).not.toMatch(/\[[^\]]*(…|\.\.\.)[^\]]*\]/);
  });

  test.fixme('bypass: empty contacts - the details row is not output (6.4 → needs a stack with empty SiteSettings)', async () => {});

  test('success: /rules substitutes the limits from the configuration and does not contain a literal', async ({ page, request }) => {
    const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
    await page.goto('/rules');
    const body = await page.locator('body').innerText();
    expect(body).not.toContain('{LOCAL_LISTING_MAX_ACTIVE}');
    expect(body).toContain(`не більше ${cfg.local_listing_max_active} активних оголошень`);
    expect(body).toMatch(new RegExp(`діє ${cfg.local_listing_expiry_days} (день|дні|днів) з моменту схвалення модератором`));
    expect(body).not.toContain('30 днів з моменту публікації');
  });

  test('success: /refund shows the rates from the API when payments are on', async ({ page, request }) => {
    const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
    test.skip(cfg.payments_enabled !== true, 'PAYMENTS_ENABLED=false: таблиці немає, див. наступний тест');
    const tariffs = await (await request.get(`${API}/api/v1/local/tariffs/`)).json();
    expect(tariffs.length).toBeGreaterThan(0);
    await page.goto('/refund');
    const table = page.getByTestId('refund-tariffs');
    await expect(table).toBeVisible();
    for (const t of tariffs) await expect(table).toContainText(t.name);
  });

  test('bypass: /refund with PAYMENTS_ENABLED=false - a message instead of the table', async ({ page, request }) => {
    const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
    test.skip(cfg.payments_enabled === true, 'стек з PAYMENTS_ENABLED=true; потрібен стек з false (6.4)');
    await page.goto('/refund');
    await expect(page.getByTestId('refund-payments-off')).toContainText('Платні послуги наразі недоступні');
    await expect(page.getByTestId('refund-tariffs')).toHaveCount(0);
  });

  test('13.5: a note about unverified rates - next to the sums, not in the hero text or the footer', async ({ page, request }) => {
    const rates = await (await request.get(`${API}/api/v1/pricing/rates/`)).json();
    expect(rates.is_demo).toBe(true); // e2e_seed leaves the tariffs unverified
    await page.goto('/');
    await expect(page.getByTestId('hero-estimates').getByTestId('home-demo-note')).toHaveText(rates.demo_banner.text);
    await expect(page.getByTestId('home-demo-note')).toHaveCount(1);
    await expect(page.locator('body')).not.toContainText('Тестові тарифи');
  });

  test('bypass: the home page has no rate numbers and port names', async ({ page }) => {
    await page.goto('/');
    // The example is a stored calculation: its rates come from the API, not from the texts of the page (13.17).
    // Read from a copy: a block removed from the live page comes back when React hydrates it.
    const text = await page.locator('main').evaluate((main) => {
      const copy = main.cloneNode(true) as HTMLElement;
      copy.querySelectorAll('[data-testid="home-calc-example"], script').forEach((el) => el.remove());
      return copy.textContent ?? '';
    });
    expect(text).toContain('Пенсійний збір');
    for (const bad of ['50–150', 'Мито 10%', 'ПДВ 20%', 'Клайпед', 'Гданськ', 'buyer fee', 'virtual bid']) {
      expect(text).not.toContain(bad);
    }
    await expect(page.getByText('Акциз — залежить від палива')).toBeVisible();
  });
});

test.describe('Buyer: /me/telegram and /me/shipments', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('success: the bot name and «діє до HH:MM» are taken from the link-token response', async ({ page }) => {
    await page.route('**/api/v1/telegram/link-token/', (route) =>
      route.fulfill({
        json: {
          configured: true,
          bot_username: 'e2e_texts_bot',
          token: '00000000-0000-0000-0000-000000000002',
          expires_at: new Date(Date.now() + 30 * 60000).toISOString(),
          link: 'https://t.me/e2e_texts_bot?start=link_00000000-0000-0000-0000-000000000002',
          note: 'x',
        },
      }),
    );
    await page.goto('/me/telegram');
    await page.getByRole('button', { name: 'Прив\'язати Telegram' }).click();
    await expect(page.getByRole('link', { name: /Відкрити @e2e_texts_bot у Telegram/ })).toBeVisible();
    await expect(page.getByText(/Посилання діє до \d{2}:\d{2}/)).toBeVisible();
  });

  test('error: link: null — «ще не налаштований» and no link with t.me/?start', async ({ page }) => {
    await page.route('**/api/v1/telegram/link-token/', (route) =>
      route.fulfill({
        json: { configured: false, bot_username: null, token: null, expires_at: null, link: null, note: null },
      }),
    );
    await page.goto('/me/telegram');
    await page.getByRole('button', { name: 'Прив\'язати Telegram' }).click();
    await expect(page.getByText('ще не налаштований')).toBeVisible();
    await expect(page.locator('a[href^="https://t.me/?"], a[href="https://t.me/"]')).toHaveCount(0);
  });

  // /me/shipments - a frozen module (2.8): without SHIPMENTS_ENABLED the page gives 404.
  test('success: the empty state of containers shows the manager contact from the settings', async ({ page, request }) => {
    const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
    test.skip(cfg.shipments_enabled !== true, 'SHIPMENTS_ENABLED=false: /me/shipments віддає 404 (2.8)');
    await page.route('**/api/v1/auth/me/shipments/**', (route) => route.fulfill({ json: { count: 0, results: [] } }));
    await page.route('**/api/v1/site-settings/', (route) =>
      route.fulfill({ json: { manager_contact: '+380670000001 (E2E менеджер)' } }),
    );
    await page.goto('/me/shipments');
    await expect(page.getByText('Зверніться до менеджера, щоб додати контейнер: +380670000001 (E2E менеджер)')).toBeVisible();
  });

  test('bypass: without a manager contact - a text without the look of «: » and without an invented number', async ({ page, request }) => {
    const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
    test.skip(cfg.shipments_enabled !== true, 'SHIPMENTS_ENABLED=false: /me/shipments віддає 404 (2.8)');
    await page.route('**/api/v1/auth/me/shipments/**', (route) => route.fulfill({ json: { count: 0, results: [] } }));
    await page.route('**/api/v1/site-settings/', (route) => route.fulfill({ json: { manager_contact: '' } }));
    await page.goto('/me/shipments');
    const hint = page.getByText('Зверніться до менеджера, щоб додати контейнер', { exact: true });
    await expect(hint).toBeVisible();
  });
});

test.describe('Interface language', () => {
  test.use({ storageState: storageStatePath('buyer') });

  const PUBLIC = ['/', '/listings', '/ua', '/calculator', '/rules', '/refund'];
  for (const url of PUBLIC) {
    test(`немає російських літер [ыэъё]: ${url}`, async ({ page }) => {
      await page.goto(url);
      await expect(page.locator('h1').first()).toBeVisible();
      expect(await page.locator('body').innerText()).not.toMatch(RU);
    });
  }

  for (const url of ['/me', '/me/telegram', '/me/saved-searches', '/me/trusted-shops']) {
    test(`немає російських літер [ыэъё]: ${url}`, async ({ page }) => {
      await page.goto(url);
      await expect(page.locator('main')).toBeVisible();
      expect(await page.locator('body').innerText()).not.toMatch(RU);
    });
  }

  test('the header does not contain «Перекупам UA»', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('header')).not.toContainText('Перекупам');
  });
});
