/**
 * E2E: пошук, фільтри, обране, збережені пошуки (задача 4.4; 23-P33, 23-P34, 23-P35).
 * Дані — e2e_seed: active «Skoda Octavia» (продавець seller), active «Renault Duster» (400000 UAH),
 * pending «Toyota Camry». Курсів валют на e2e-стеку може не бути, тому цінові перевірки — у гривні
 * (UAH не потребує курсу).
 */
import type { APIRequestContext, Page, Route } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

const GUEST = { cookies: [], origins: [] };
const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

type Item = { id: number; make: string; model: string };

async function sellerListingId(owner: APIRequestContext, make: string, model: string): Promise<number> {
  const body = await (await owner.get('/api/v1/local/my-listings/')).json();
  const items: Item[] = Array.isArray(body) ? body : body.results;
  const found = items.find((l) => l.make === make && l.model === model);
  if (!found) throw new Error(`e2e_seed: немає оголошення ${make} ${model}`);
  return found.id;
}

/** Removes every favorite of the role (DELETE by query string) so the empty state is reachable. */
async function clearFavorites(api: APIRequestContext) {
  for (let i = 0; i < 5; i++) {
    const body = await (await api.get('/api/v1/favorites/')).json();
    if (body.results.length === 0) return;
    for (const f of body.results) {
      await api.delete(`/api/v1/favorites/?listing_type=${f.listing_type}&listing_id=${f.listing_id}`);
    }
  }
}

async function clearE2ESavedSearches(api: APIRequestContext) {
  const body = await (await api.get('/api/v1/saved-searches/')).json();
  for (const s of body.results) {
    if (String(s.name).startsWith('[E2E]')) await api.delete(`/api/v1/saved-searches/${s.id}/`);
  }
}

const catalogCard = (page: Page, make: string) => page.getByRole('article').filter({ hasText: make });

test.describe('Фільтри каталогу /ua (P33)', () => {

  test('успіх: марка й ціна → URL → перезавантаження відновлює поля і видачу', async ({ page }) => {
    await page.goto('/ua');
    await page.getByLabel('Марка', { exact: true }).fill('Renault');
    await page.getByLabel('Ціна від', { exact: true }).fill('300000');
    await page.getByLabel('Ціна до', { exact: true }).fill('500000');

    await expect(page).toHaveURL(/[?&](make=Renault|make_id=\d+)(&|$)/);
    await expect(page).toHaveURL(/price_min=300000/);
    await expect(page).toHaveURL(/price_max=500000/);
    await expect(catalogCard(page, 'Renault').first()).toBeVisible();

    await page.reload();
    await expect(page.getByLabel('Марка', { exact: true })).toHaveValue('Renault');
    await expect(page.getByLabel('Ціна від', { exact: true })).toHaveValue('300000');
    await expect(page.getByLabel('Ціна до', { exact: true })).toHaveValue('500000');
    await expect(catalogCard(page, 'Renault').first()).toBeVisible();
    await expect(catalogCard(page, 'Skoda')).toHaveCount(0);
  });

  test('обхід: другий фільтр → «Назад» → поля і видача відповідають першому', async ({ page }) => {
    await page.goto('/ua');
    // Enter finishes the field: a history entry of its own, unlike the pause of typing
    await page.getByLabel('Марка', { exact: true }).fill('Renault');
    await page.getByLabel('Марка', { exact: true }).press('Enter');
    // make_id when the make list has loaded by then, make otherwise.
    await expect(page).toHaveURL(/[?&](make=Renault|make_id=\d+)(&|$)/);
    const first = page.url();
    await expect(catalogCard(page, 'Renault').first()).toBeVisible();

    await page.getByLabel('Марка', { exact: true }).fill('Skoda');
    await page.getByLabel('Марка', { exact: true }).press('Enter');
    await expect(page).not.toHaveURL(first);
    await expect(catalogCard(page, 'Skoda').first()).toBeVisible();

    await page.goBack();
    await expect(page).toHaveURL(first);
    await expect(page.getByLabel('Марка', { exact: true })).toHaveValue('Renault');
    await expect(catalogCard(page, 'Renault').first()).toBeVisible();
    await expect(catalogCard(page, 'Skoda')).toHaveCount(0);
  });

  test('обхід: price_min=abc&page=abc → сторінка відкрита, є «Некоректні параметри фільтра» і «Скинути фільтри»', async ({ page }) => {
    const resp = await page.goto('/ua?price_min=abc&page=abc');
    expect(resp?.status()).toBe(200);
    await expect(page.locator('body')).not.toContainText('Application error');
    await expect(page.getByTestId('ua-filter-error')).toContainText('Некоректні параметри фільтра');
    await page.getByRole('link', { name: 'Скинути фільтри' }).click();
    await expect(page).toHaveURL(/\/ua$/);
    await expect(page.getByTestId('ua-filter-error')).toHaveCount(0);
  });

  test('обхід: page=abc без інших фільтрів → перша сторінка, не помилка', async ({ page }) => {
    const resp = await page.goto('/ua?page=abc');
    expect(resp?.status()).toBe(200);
    await expect(page.getByTestId('ua-filter-error')).toHaveCount(0);
    await expect(page.getByRole('article').first()).toBeVisible();
  });
});

test.describe('Обране (P34)', () => {
  test.describe('покупець', () => {
    test.use({ storageState: storageStatePath('buyer') });
    test.beforeEach(async ({ api }) => {
      await clearFavorites(await api('buyer'));
    });

    test('успіх: додати → є в /me/favorites → прибрати → порожній стан', async ({ page, api }) => {
      const id = await sellerListingId(await api('seller'), 'Skoda', 'Octavia');
      await page.goto(`/local/${id}`);
      const added = page.waitForResponse((r) => r.url().endsWith('/api/v1/favorites/') && r.request().method() === 'POST');
      await page.getByRole('button', { name: 'Додати в обране' }).first().click();
      expect((await added).status()).toBe(201);
      await expect(page.getByRole('button', { name: 'Прибрати з обраного' }).first()).toBeVisible();

      await page.goto('/me/favorites');
      await expect(page.getByRole('link', { name: /Skoda Octavia/ }).first()).toBeVisible();

      const removed = page.waitForRequest((r) => r.url().includes('/api/v1/favorites/') && r.method() === 'DELETE');
      await page.getByRole('button', { name: 'Прибрати', exact: true }).click();
      const req = await removed;
      // 10-Q17: the target travels in the query string, there is no JSON body.
      expect(req.url()).toContain(`listing_type=local&listing_id=${id}`);
      expect(req.postData()).toBeNull();
      await expect(page.getByText('Тут будуть збережені оголошення.')).toBeVisible();
    });

    test('прибране з обраного повертається кнопкою «Скасувати»', async ({ page, api }) => {
      const id = await sellerListingId(await api('seller'), 'Skoda', 'Octavia');
      const buyer = await api('buyer');
      const target = { listing_type: 'local', listing_id: id };
      expect((await buyer.post('/api/v1/favorites/', { data: target })).status()).toBe(201);
      await page.goto('/me/favorites');
      const saved = page.getByRole('main').getByRole('link', { name: /Skoda Octavia/ });
      await page.getByRole('button', { name: 'Прибрати', exact: true }).click();
      await expect(page.getByRole('status').filter({ hasText: /Прибрано з обраного: .*Skoda Octavia/ })).toBeVisible();
      await expect(saved).toHaveCount(0);

      await page.getByRole('button', { name: 'Скасувати' }).click();
      await expect(saved).not.toHaveCount(0);
      await expect(page.getByTestId('favorite-removed')).toHaveCount(0);
      const list = await (await buyer.get('/api/v1/favorites/')).json();
      expect(list.results.map((f: { listing_id: number }) => f.listing_id)).toEqual([id]);
    });

    test('недоступне оголошення: заглушка з текстом і кнопкою «Прибрати» (мок API)', async ({ page }) => {
      let deleteUrl = '';
      await page.route('**/api/v1/favorites/**', (route) => {
        if (route.request().method() === 'DELETE') {
          deleteUrl = route.request().url();
          return json(route, { deleted: true });
        }
        return json(route, {
          count: 1, next: null, previous: null,
          results: [{
            id: 7001, listing_type: 'local', listing_id: 987654, unavailable: true,
            unavailable_text: 'Оголошення більше недоступне', created_at: new Date().toISOString(),
          }],
        });
      });
      await page.goto('/me/favorites');
      await expect(page.getByTestId('favorite-unavailable')).toContainText('Оголошення більше недоступне');
      await page.getByRole('button', { name: 'Прибрати', exact: true }).click();
      await expect(page.getByText('Тут будуть збережені оголошення.')).toBeVisible();
      await expect(page.getByRole('button', { name: 'Скасувати' })).toHaveCount(0); // it could not be added again
      expect(deleteUrl).toContain('listing_type=local&listing_id=987654');
    });

    test('обхід: pending-оголошення в обране через API → 404, сміття → 400, DELETE без типу → 400', async ({ api }) => {
      const pendingId = await sellerListingId(await api('seller'), 'Toyota', 'Camry');
      const buyer = await api('buyer');
      const hidden = await buyer.post('/api/v1/favorites/', { data: { listing_type: 'local', listing_id: pendingId } });
      expect(hidden.status()).toBe(404);
      const missing = await buyer.post('/api/v1/favorites/', { data: { listing_type: 'local', listing_id: 99999999 } });
      expect(missing.status()).toBe(404);
      // Не розкриваємо існування: однакове тіло для прихованого й неіснуючого.
      expect(await hidden.json()).toEqual(await missing.json());
      const garbage = await buyer.post('/api/v1/favorites/', { data: { listing_type: 'local', listing_id: 'abc' } });
      expect(garbage.status()).toBe(400);
      const noType = await buyer.delete(`/api/v1/favorites/?listing_id=${pendingId}`);
      expect(noType.status()).toBe(400);
      const list = await (await buyer.get('/api/v1/favorites/')).json();
      expect(list.results.map((f: { listing_id: number }) => f.listing_id)).not.toContain(pendingId);
    });

    test('помилка API: сердечко заповнюється одразу, а після відмови повертається з текстом помилки', async ({ page, api }) => {
      const id = await sellerListingId(await api('seller'), 'Skoda', 'Octavia');
      let answer = () => {};
      const held = new Promise<void>((resolve) => { answer = resolve; });
      await page.route('**/api/v1/favorites/', async (route) => {
        if (route.request().method() !== 'POST') return route.fallback();
        await held;
        return json(route, { detail: 'Забагато запитів' }, 429);
      });
      await page.goto(`/local/${id}`);
      await page.getByRole('button', { name: 'Додати в обране' }).first().click();
      await expect(page.getByRole('button', { name: 'Прибрати з обраного' }).first()).toBeVisible(); // no answer yet
      answer();
      await expect(page.getByRole('alert').filter({ hasText: 'Забагато запитів' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Додати в обране' }).first()).toBeVisible();
    });
  });

  test.describe('гість', () => {
    test.use({ storageState: GUEST });

    test('обхід: гість натискає «сердце» → /login, запиту на додавання немає', async ({ page, api }) => {
      const id = await sellerListingId(await api('seller'), 'Skoda', 'Octavia');
      await page.goto(`/local/${id}`);
      await expectNoRequest(
        page,
        (r) => r.url().includes('/api/v1/favorites/') && r.method() === 'POST',
        async () => {
          await page.getByRole('button', { name: 'Додати в обране' }).first().click();
          await expect(page).toHaveURL(/\/login/);
        },
      );
    });
  });
});

test.describe('Збережені пошуки (P35)', () => {
  test.describe('покупець', () => {
    test.use({ storageState: storageStatePath('buyer') });
    test.beforeEach(async ({ api }) => {
      await clearE2ESavedSearches(await api('buyer'));
    });

    test('успіх: фільтр → «Зберегти пошук» → запис у /me/saved-searches → видалити', async ({ page }) => {
      const name = '[E2E] Пошук Renault';
      await page.goto('/ua?make=Renault');
      const config = page.waitForResponse((r) => r.url().endsWith('/api/v1/saved-searches/config/'));
      await page.getByRole('button', { name: 'Зберегти пошук' }).click();
      const dialog = page.getByRole('dialog');
      // The frequency text comes from GET /saved-searches/config/, it is not hardcoded in the page.
      const { schedule_text } = await (await config).json();
      await expect(dialog.getByText(schedule_text)).toBeVisible();
      await dialog.getByLabel('Назва').fill(name);
      const saved = page.waitForResponse((r) => r.url().endsWith('/api/v1/saved-searches/') && r.request().method() === 'POST');
      await dialog.getByRole('button', { name: 'Зберегти', exact: true }).click();
      expect((await saved).status()).toBe(201);
      await expect(page.getByText('Пошук збережено!')).toBeVisible();

      await page.goto('/me/saved-searches');
      const row = page.getByRole('listitem').filter({ hasText: name });
      await expect(row).toBeVisible();
      await row.getByRole('button', { name: 'Видалити' }).click();
      await page.getByRole('dialog').getByRole('button', { name: 'Видалити' }).click();
      await expect(page.getByRole('listitem').filter({ hasText: name })).toHaveCount(0);
    });

    test('обхід: у URL лише ordering → кнопки «Зберегти пошук» немає', async ({ page }) => {
      await page.goto('/ua?ordering=price');
      await expect(page.getByRole('heading', { name: 'Авто в Україні', level: 1 })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Зберегти пошук' })).toHaveCount(0);
    });

    test('помилка: ліміт збережених пошуків — текст з API у діалозі', async ({ page }) => {
      await page.route('**/api/v1/saved-searches/', (route) => (
        route.request().method() === 'POST'
          ? json(route, { detail: 'Досягнуто ліміт збережених пошуків.' }, 400)
          : route.fallback()
      ));
      await page.goto('/ua?make=Renault');
      await page.getByRole('button', { name: 'Зберегти пошук' }).click();
      await page.getByRole('dialog').getByRole('button', { name: 'Зберегти', exact: true }).click();
      await expect(page.getByRole('dialog').getByRole('alert')).toContainText('Досягнуто ліміт збережених пошуків.');
    });
  });

  test.describe('гість', () => {
    test.use({ storageState: GUEST });

    test('обхід: гість натискає «Зберегти пошук» → /login, запиту на збереження немає', async ({ page }) => {
      await page.goto('/ua?make=Renault');
      await expectNoRequest(
        page,
        (r) => r.url().includes('/api/v1/saved-searches/') && r.method() === 'POST',
        async () => {
          await page.getByRole('button', { name: 'Зберегти пошук' }).click();
          await expect(page).toHaveURL(/\/login/);
        },
      );
    });
  });
});
