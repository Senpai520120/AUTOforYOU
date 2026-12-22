/**
 * E2E: сторінки кабінету на даних e2e_seed (23-P5).
 */
import { test, expect, storageStatePath } from './fixtures';

test.describe('Кабінет seller', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('/me/local-listings: активне і pending-оголошення [E2E]', async ({ page }) => {
    await page.goto('/me/local-listings');
    await expect(page.getByRole('heading', { name: 'Мої оголошення' })).toBeVisible();

    const active = page.getByRole('link', { name: 'Skoda Octavia 2018' });
    const pending = page.getByRole('link', { name: 'Toyota Camry 2018' });
    await expect(active).toBeVisible();
    await expect(pending).toBeVisible();

    // Статус перевіряємо в межах картки конкретного оголошення, а не по сторінці загалом.
    const activeCard = page.locator('div.rounded-xl').filter({ has: active });
    const pendingCard = page.locator('div.rounded-xl').filter({ has: pending });
    await expect(activeCard.getByText('Активне', { exact: true })).toBeVisible();
    await expect(pendingCard.getByText('На модерації', { exact: true })).toBeVisible();
    await expect(pendingCard.getByText('Очікує перевірки модератором')).toBeVisible();
  });
});

test.describe('Кабінет buyer', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('/me/messages: діалог із seller відкривається і показує повідомлення', async ({ page }) => {
    await page.goto('/me/messages');
    const conv = page.getByRole('button', { name: /Користувач/ }).filter({ hasText: 'Skoda Octavia' });
    await expect(conv).toBeVisible();
    await conv.click();

    await expect(page.getByRole('link', { name: 'Переглянути оголошення →' })).toBeVisible();
    // Текст є і в списку діалогів, і в треді; тред — останній.
    await expect(page.getByText('[E2E] Здравствуйте!').last()).toBeVisible();
  });

  test('13.14: вимкнені модулі — без плиток', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    await page.goto('/me');
    const main = page.getByRole('main');
    await expect(main.getByRole('link', { name: /^Мої розрахунки/ })).toBeVisible();
    for (const [path, on] of [['/me/shipments', s.shipments_enabled], ['/dealers/apply', s.dealers_enabled], ['/b2b', false]] as const) {
      await expect(main.locator(`a[href="${path}"]`), path).toHaveCount(on ? 1 : 0);
    }
  });

  test('13.14: пряма адреса вимкненого B2B — 404', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(s.b2b_enabled, 'B2B увімкнено: сторінка відкривається');
    await page.goto('/b2b');
    await expect(page.getByRole('heading', { name: 'Сторінку не знайдено' })).toBeVisible();
  });

  test.fixme('2.8 → модуль заморожено до 2.9/2.10/2.11/3.3: /me/shipments: контейнер [E2E]', async ({ page }) => {
    await page.goto('/me/shipments');
    await expect(page.getByRole('heading', { name: 'Мої контейнери' })).toBeVisible();
    await expect(page.getByText('E2E-0000001')).toBeVisible();
  });

  for (const [path, heading] of [
    ['/me/favorites', 'Обране'],
    ['/me/deals', 'Мої угоди'],
    ['/me/notifications', 'Сповіщення'],
  ] as const) {
    test(`${path} відкривається без помилок консолі`, async ({ page }) => {
      const errors: string[] = [];
      page.on('pageerror', (e) => errors.push(e.message));

      await page.goto(path);
      await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
      // Завантаження даних закінчене, коли зник індикатор.
      await expect(page.getByText(/^Завантаження/)).toHaveCount(0);

      expect(errors, `pageerror: ${errors.join(' | ')}`).toEqual([]);
    });
  }

  test.fixme('08-Q6 → задача 6.2: помилка API /favorites показується, а не порожній стан', async ({ page }) => {
    await page.route('**/api/v1/favorites/**', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"boom"}' }),
    );
    await page.goto('/me/favorites');
    await expect(page.getByRole('heading', { name: 'Обране', level: 1 })).toBeVisible();
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(page.getByText('Тут будуть збережені оголошення.')).toHaveCount(0);
  });
});
