/**
 * E2E: small UX fixes of 2026-12-24 (volume in litres, «back», password toggle, feed counter).
 */
import { test, expect, storageStatePath } from './fixtures';

const EXACT_CC = '1598';
const VOLUME_HOME = 'Об’єм двигуна, л';
const VOLUME_CALC = "Об'єм двигуна, л";

test.describe('Об’єм двигуна і результат в адресі', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('з головної — одразу результат, перезавантаження його зберігає', async ({ page }) => {
    await page.goto('/');
    const form = page.getByTestId('hero-import-form');
    await form.getByLabel('Ціна лоту, $').fill('8500');
    await form.getByLabel(VOLUME_HOME).selectOption('1600');
    await form.getByLabel('Рік випуску').fill('2019');
    await form.getByRole('button', { name: 'Порахувати вартість' }).click();
    const result = page.getByTestId('calc-result');
    await expect(result).toBeVisible();
    await expect(result).toContainText(/Розрахунок №\d+/);
    await expect(page).toHaveURL(url => url.searchParams.get('engine_cc') === '1600'
      && url.searchParams.get('vehicle_year') === '2019' && url.searchParams.get('show') === '1');

    await page.reload();
    await expect(result).toBeVisible();
    await expect(page.getByLabel(VOLUME_CALC, { exact: true })).toHaveValue('1600');
  });

  test('точний об’єм із посилання лишається окремим пунктом', async ({ page }) => {
    await page.goto(`/calculator?engine_cc=${EXACT_CC}`);
    const volume = page.getByLabel(VOLUME_CALC, { exact: true });
    await expect(volume).toHaveValue(EXACT_CC);
    await expect(volume.getByRole('option', { name: `1,6 л (${EXACT_CC} см³)` })).toBeAttached();
  });
});

test.describe('«← Назад»', () => {
  test('прямий вхід — на сторінку з крихт, після переходу — туди, звідки прийшли', async ({ page }) => {
    await page.goto('/contacts');
    const back = page.getByRole('main').getByRole('link', { name: 'Назад' });
    await expect(back).toHaveAttribute('href', '/');

    await page.goto('/calculator?fuel_type=diesel');
    await page.getByRole('contentinfo').getByRole('link', { name: 'Контакти', exact: true }).click();
    await expect(page).toHaveURL(/\/contacts$/);
    await back.click();
    await expect(page).toHaveURL(/\/calculator\?fuel_type=diesel$/);
  });
});

test.describe('Пароль', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('кнопка показує і ховає введене', async ({ page }) => {
    await page.goto('/login');
    const password = page.getByLabel('Пароль', { exact: true });
    const toggle = page.getByRole('button', { name: 'Показати пароль' });
    await password.fill('Kolo-4821x');
    await expect(password).toHaveAttribute('type', 'password');
    await toggle.click();
    await expect(toggle).toHaveAttribute('aria-pressed', 'true');
    await expect(password).toHaveAttribute('type', 'text');
    await toggle.click();
    await expect(password).toHaveAttribute('type', 'password');
  });
});

test.describe('Головна: марки у «Купити в Україні»', () => {
  test('марка з чипа потрапляє в пошук', async ({ page, request }) => {
    const { c2c_enabled } = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!c2c_enabled, 'Каталог вимкнений');
    await page.goto('/');
    const tab = page.getByRole('tab', { name: 'Купити в Україні' });
    await expect(async () => {
      await tab.click();
      await expect(tab).toHaveAttribute('aria-selected', 'true', { timeout: 500 });
    }).toPass();
    const form = page.getByTestId('hero-catalog-form');
    const chip = form.getByRole('button', { name: 'Toyota', exact: true });
    await chip.click();
    await expect(chip).toHaveAttribute('aria-pressed', 'true');
    await expect(form.getByLabel('Марка', { exact: true })).toHaveValue('Toyota');
    await form.getByRole('button', { name: 'Знайти авто' }).click();
    await expect(page).toHaveURL(/\/ua\?make=Toyota/);
  });
});

test.describe('Лічильник заявок у стрічці майстра', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('плитка показує «9+» і називає число словами', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!s.service_feed_enabled, 'Стрічка заявок вимкнена');
    await page.route('**/api/v1/auth/profile/', async route => {
      const response = await route.fetch();
      if (!response.ok()) return route.fulfill({ response });
      await route.fulfill({ response, json: { ...(await response.json()), has_master_profile: true } });
    });
    await page.route('**/api/v1/services/feed/unseen/', route => route.fulfill({ json: { count: 12 } }));
    await page.goto('/me');
    const tile = page.getByRole('main').getByRole('link', { name: /^Стрічка/ });
    await expect(tile).toContainText('9+');
    await expect(tile).toHaveAccessibleName(/12 нових заявок/);
  });
});

test.describe('Вхід, лот і назви', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('гість зі «Стати дилером» бачить, навіщо вхід @smoke', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!s.dealers_enabled, 'розділ дилерів вимкнено');
    await page.goto('/dealers/apply');
    await expect(page).toHaveURL(/\/login\?next=/);
    await expect(page.getByTestId('dealer-apply-notice')).toContainText('подати заявку на статус дилера');
  });

  test('сторінка лота: шлях до каталогу лотів, без порожніх полів', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!s.lots_enabled, 'лоти вимкнено');
    const lots = (await (await request.get('/api/v1/listings/')).json()).results;
    test.skip(lots.length === 0, 'лотів немає');
    await page.goto(`/listings/${lots[0].id}`);
    await expect(page.getByTestId('breadcrumbs').getByRole('link', { name: 'Лоти з аукціонів' })).toHaveAttribute('href', '/listings');
    const values = page.getByRole('main').getByRole('definition');
    await expect(values.first()).toBeVisible();
    expect((await values.allInnerTexts()).filter(t => t.trim() === '' || t.trim() === '—')).toEqual([]);
  });
});

test.describe('Кабінет: шлях назад і без глухих кутів', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('налаштування сповіщень ведуть назад до сповіщень @smoke', async ({ page }) => {
    await page.goto('/me/notifications/settings');
    await page.getByRole('main').getByRole('link', { name: '← Сповіщення' }).click();
    await expect(page).toHaveURL(/\/me\/notifications$/);
  });

  for (const path of ['/me/dealer-page', '/me/local-listings/import']) {
    test(`${path}: не дилер бачить заявку, лише коли її приймають`, async ({ page, request }) => {
      const real = await (await request.get('/api/v1/site-settings/')).json();
      const apply = page.getByRole('main').getByRole('link', { name: 'Стати дилером' });
      for (const enabled of [true, false]) {
        await page.route('**/api/v1/site-settings/', route => route.fulfill({ json: { ...real, dealers_enabled: enabled } }));
        const settings = page.waitForResponse('**/api/v1/site-settings/');
        await page.goto(path);
        await settings;
        await expect(page.getByText('перевіреним дилерам')).toBeVisible();
        await expect(apply).toHaveCount(enabled ? 1 : 0);
      }
    });
  }
});
