/**
 * E2E: юридичні сторінки та підвал показують реквізити з налаштувань сайту (задача 1.12).
 * Налаштування виставляє `manage.py e2e_seed` (E2E_SITE_SETTINGS).
 */
import { test, expect } from './fixtures';

const PAGES = ['/privacy', '/terms', '/refund', '/rules', '/cookies'] as const;

test.describe('Юридичні сторінки з реквізитами', () => {
  for (const path of PAGES) {
    test(`${path}: реквізити, email, дата; плашки «Шаблон» немає`, async ({ page }) => {
      const resp = await page.goto(path);
      expect(resp?.status()).toBe(200);
      const main = page.locator('main');

      await expect(main.getByText('[E2E] Тестовий Власник').first()).toBeVisible();
      await expect(main.getByText('1234567890').first()).toBeVisible();
      await expect(main.getByText('Останнє оновлення: 01.10.2026')).toBeVisible();
      await expect(page.getByText('Шаблон — потребує перевірки юристом')).toHaveCount(0);
      await expect(main.getByText('Реквізити власника ще не заповнені')).toHaveCount(0);
      await expect(main.getByText(/заповнити|вписати|\[X\]/)).toHaveCount(0);
    });
  }

  test('privacy: email для звернень, /me/data, омбудсман, партнер без вигадок', async ({ page }) => {
    await page.goto('/privacy');
    const main = page.locator('main');

    await expect(main.getByRole('link', { name: 'privacy@e2e.test' })).toBeVisible();
    await expect(main.getByRole('link', { name: 'Мої дані' })).toHaveAttribute('href', '/me/data');
    await expect(main.getByText('Уповноваженого Верховної Ради України з прав людини')).toBeVisible();
    // partner_name задано в сіді (потрібен для заявок, задача 2.3): показується саме воно.
    await expect(page.getByTestId('privacy-partner')).toContainText('[E2E] Партнер');
    await expect(main.getByText(/переглянуті оголошення/i)).toHaveCount(0);
    await expect(main.getByText('Ім\'я й телефон клієнта в цю групу не передаються')).toBeVisible();
  });

  test('terms: контактний email', async ({ page }) => {
    await page.goto('/terms');
    await expect(page.locator('main').getByRole('link', { name: 'support@e2e.test' })).toBeVisible();
  });

  test('підвал: реквізити, контакти, Telegram, 5 посилань і дисклеймер партнера', async ({ page }) => {
    await page.goto('/terms');
    const footer = page.locator('footer');

    const requisites = footer.getByTestId('footer-requisites');
    await expect(requisites).toContainText('[E2E] Тестовий Власник');
    await expect(requisites).toContainText('1234567890');
    await expect(requisites).toContainText('support@e2e.test');
    await expect(requisites).toContainText('+380500000000');
    // 13.13: Telegram вынесен из реквизитов в отдельную колонку.
    await expect(footer.getByTestId('footer-telegram-channel')).toHaveAttribute('href', 'https://t.me/e2e_channel');
    for (const href of ['/terms', '/rules', '/refund', '/privacy', '/cookies']) {
      await expect(footer.locator(`a[href="${href}"]`)).toHaveCount(1);
    }
    // 10.8: в дисклеймер подставляется имя партнёра из SiteSettings (partnerPhrase).
    await expect(footer.getByText(/Послугу пригону надає партнер( .+)?, а не AUTOforYOU/)).toBeVisible();
  });

  // Порожні налаштування: у e2e-сіді вони заповнені, а змінити їх з браузера немає як
  // (серверний fetch Next не перехоплюється page.route; адмін-API для налаштувань немає).
  // Порожній стан покриває Django-тест site_settings/tests.py і ручна перевірка.
  test.fixme('порожні налаштування: «Реквізити власника ще не заповнені адміністратором» і плашка «Шаблон» → 1.12 (потрібен e2e-перемикач налаштувань)', async () => {});
});

test.describe('Підвал колонками (13.13)', () => {
  test('колонки: «Покупцям» з калькулятором, Telegram і реквізити в колонках, без порожніх рядків', async ({ page }) => {
    await page.goto('/terms');
    const footer = page.locator('footer');
    await expect(footer.getByTestId('footer-col-buyers').getByRole('link', { name: 'Калькулятор', exact: true })).toHaveAttribute('href', '/calculator');
    await expect(footer.getByTestId('footer-col-company').getByTestId('footer-requisites')).toBeVisible();
    await expect(footer.getByTestId('footer-col-telegram')).toBeVisible();
    // Нет пустых пунктов: каждая колонка с заголовком и каждая строка реквизитов с текстом.
    for (const li of await footer.getByTestId('footer-requisites').getByRole('listitem').all()) {
      expect((await li.innerText()).trim()).not.toBe('');
    }
    await expect(footer.locator('section:not(:has(a, li))')).toHaveCount(0);
    // Юридические ссылки — нижней строкой, вне колонок.
    await expect(footer.getByRole('navigation', { name: 'Юридичні документи' }).locator('a[href="/privacy"]')).toHaveCount(1);
    await expect(footer.getByTestId('footer-columns').locator('a[href="/privacy"]')).toHaveCount(0);
  });

  test('«Дилерам» только при dealers_enabled (/dealers/apply)', async ({ page, request }) => {
    const data = await (await request.get('/api/v1/site-settings/')).json();
    await page.goto('/terms');
    const footer = page.locator('footer');
    const on = data.dealers_enabled === true;
    await expect(footer.getByTestId('footer-col-dealers')).toHaveCount(on ? 1 : 0);
    await expect(footer.locator('a[href="/dealers/apply"]')).toHaveCount(on ? 1 : 0);
    if (!on) await expect(footer.getByRole('heading', { name: 'Дилерам' })).toHaveCount(0);
  });

  test.describe('мобильный @mobile', () => {
    test.use({ viewport: { width: 375, height: 800 } });

    test('на 375 px колонки в столбик: один левый край, без горизонтального скролла', async ({ page }) => {
      await page.goto('/terms');
      const cols = page.locator('footer').getByTestId('footer-columns').locator('> section');
      expect(await cols.count()).toBeGreaterThan(1);
      const boxes = await cols.evaluateAll((els) => els.map((e) => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y }; }));
      for (const b of boxes) expect(b.x).toBe(boxes[0].x);
      for (let i = 1; i < boxes.length; i++) expect(boxes[i].y).toBeGreaterThan(boxes[i - 1].y);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    });
  });
});
