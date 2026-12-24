/**
 * E2E: каталог імпорту з США та калькулятор вартості «під ключ».
 *
 * Запуск:
 *   docker compose up -d          (з кореня репозиторію)
 *   cd frontend && npx playwright test
 */
import { test, expect } from './fixtures';
import { fillCalcForm } from './helpers/calc-form';

// Текст заголовка демо-банера. Навмисно не збігається з текстом у футері
// («Тестові тарифи — всі розрахунки є демонстраційними»), інакше перевірка
// відсутності банера ловила б футер і завжди була б хибною.
const DEMO_BANNER = 'Тестові тарифи — розрахунок демонстраційний';

test.describe('Каталог імпорту з США @smoke', () => {
  test.fixme('2.8 → модуль заморожено до 2.9/2.10/2.11/3.3: сторінка каталогу відповідає 200 і рендерить заголовок', async ({ page }) => {
    const resp = await page.goto('/listings');
    expect(resp?.status()).toBe(200);
    await expect(page).toHaveTitle(/AUTOforYOU/);
    await expect(page.getByRole('heading', { name: 'Каталог автомобілів' })).toBeVisible();
  });

  test.fixme('2.8 → модуль заморожено до 2.9/2.10/2.11/3.3: демо-банер на каталозі не показується', async ({ page }) => {
    // DemoBanner рендериться тільки на /calculator і всередині CalcBreakdown.
    // Раніше цей тест називався «demo banner is visible on catalog page»,
    // оголошував локатор банера і не перевіряв його — був зеленим завжди.
    await page.goto('/listings');
    await expect(page.getByText(DEMO_BANNER)).toHaveCount(0);
  });
});

test.describe('Калькулятор вартості', () => {
  // Банер — за is_demo з API (2.6): на сид-тарифах (неперевірених) він видно.
  test('форма містить підписані поля і демо-банер', async ({ page }) => {
    await page.goto('/calculator');
    await expect(page).toHaveTitle(/AUTOforYOU/);

    await expect(page.getByLabel('Ціна аукціону ($)', { exact: true })).toBeVisible();
    await expect(page.getByLabel("Об'єм двигуна, л", { exact: true })).toBeVisible();
    await expect(page.getByLabel('Рік випуску', { exact: true })).toBeVisible();
    await expect(page.getByLabel('Тип палива', { exact: true })).toBeVisible();

    await expect(page.getByText(DEMO_BANNER).first()).toBeVisible();
  });

  test('розрахунок повертає повну деталізацію вартості', async ({ page }) => {
    await page.goto('/calculator');

    await page.getByLabel('Ціна аукціону ($)', { exact: true }).fill('5000');
    await page.getByLabel("Об'єм двигуна, л", { exact: true }).selectOption('2000');
    await page.getByLabel('Рік випуску', { exact: true }).fill('2018');
    await fillCalcForm(page);
    await page.getByRole('button', { name: 'Розрахувати' }).click();

    // Раніше тут стояв if (count > 0) навколо кліку і waitForTimeout(3000):
    // тест був зеленим навіть якщо кнопки не існує, а розрахунок не відбувся.
    await expect(
      page.getByRole('heading', { name: 'Деталізація вартості «під ключ»' }),
    ).toBeVisible();

    for (const article of [
      'Ціна аукціону',
      'Аукціонний збір',
      'Логістика США',
      'Морський фрахт',
      'Мито 10%',
      'ПДВ 20%',
    ]) {
      await expect(page.getByRole('cell', { name: article, exact: true })).toBeVisible();
    }
    // Відсоток пенсійного збору — з applied_rates відповіді (2.6), а не з коду.
    await expect(page.getByRole('cell', { name: /^Пенсійний збір \d+(\.\d+)?%$/ })).toBeVisible();

    // Підсумок має бути додатним числом, а не прочерком.
    const total = page.getByRole('row').filter({ hasText: 'РАЗОМ' });
    await expect(total).toBeVisible();
    await expect(total).not.toContainText('—');
  });
});

test.describe('Обробка помилок', () => {
  test('невідомий маршрут повертає 404 і сторінку не знайдено', async ({ page }) => {
    const resp = await page.goto('/this-page-does-not-exist-xyz');
    expect(resp?.status()).toBe(404);
    await expect(page.getByRole('heading', { name: 'Сторінку не знайдено' })).toBeVisible();
  });
});

test.describe('13.18: свіжі оголошення на головній', () => {
  test('лише з C2C і від порогу; картки ведуть на оголошення, без [DEMO]', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    const list = s.c2c_enabled ? await (await request.get('/api/v1/local/listings/')).json() : { count: 0 };
    const shown = !!s.home_listings_min && list.count >= s.home_listings_min;
    await page.goto('/');
    const feed = page.getByTestId('home-fresh-listings');
    await expect(feed).toHaveCount(shown ? 1 : 0);
    if (!shown) return;
    await expect(feed).not.toContainText('[DEMO]');
    for (const link of await feed.locator('a[data-card-link]').all()) {
      await expect(link).toHaveAttribute('href', /^\/local\/\d+$/);
    }
    expect(await feed.innerHTML()).not.toContain('tel:');
  });
});
