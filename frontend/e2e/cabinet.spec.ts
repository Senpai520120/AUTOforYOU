/**
 * E2E: cabinet pages on e2e_seed data (23-P5).
 */
import type { APIRequestContext, Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { cabinetGroupOrder, type CabinetGroupId } from '../lib/cabinet';
import { sectionFlags } from '../lib/sections';
import type { User } from '../lib/types';

test.describe('Seller cabinet', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('/me/local-listings: active and pending [E2E] listings', async ({ page }) => {
    await page.goto('/me/local-listings');
    await expect(page.getByRole('heading', { name: 'Мої оголошення' })).toBeVisible();

    const active = page.getByRole('link', { name: 'Skoda Octavia 2018' });
    const pending = page.getByRole('link', { name: 'Toyota Camry 2018' });
    await expect(active).toBeVisible();
    await expect(pending).toBeVisible();

    // We check the status within the card of a specific listing, not across the whole page.
    const activeCard = page.locator('div.rounded-xl').filter({ has: active });
    const pendingCard = page.locator('div.rounded-xl').filter({ has: pending });
    await expect(activeCard.getByText('Активне', { exact: true })).toBeVisible();
    await expect(pendingCard.getByText('На модерації', { exact: true })).toBeVisible();
    await expect(pendingCard.getByText('Очікує перевірки модератором')).toBeVisible();
  });
});

test.describe('Buyer cabinet', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('/me/messages: dialog with seller opens and shows messages', async ({ page }) => {
    await page.goto('/me/messages');
    const conv = page.getByRole('button', { name: /Користувач/ }).filter({ hasText: 'Skoda Octavia' });
    await expect(conv).toBeVisible();
    await conv.click();

    await expect(page.getByRole('link', { name: 'Переглянути оголошення →' })).toBeVisible();
    // The text is in both the dialog list and the thread; the thread is the last one.
    await expect(page.getByText('[E2E] Здравствуйте!').last()).toBeVisible();
  });

  test('13.14: disabled modules — no tiles', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    await page.goto('/me');
    const main = page.getByRole('main');
    await expect(main.getByRole('link', { name: /^Мої розрахунки/ })).toBeVisible();
    for (const [path, on] of [['/me/shipments', s.shipments_enabled], ['/dealers/apply', s.dealers_enabled], ['/b2b', false]] as const) {
      await expect(main.locator(`a[href="${path}"]`), path).toHaveCount(on ? 1 : 0);
    }
  });

  test('13.14: direct address of disabled B2B — 404', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(s.b2b_enabled, 'B2B увімкнено: сторінка відкривається');
    await page.goto('/b2b');
    await expect(page.getByRole('heading', { name: 'Сторінку не знайдено' })).toBeVisible();
  });

  test.fixme('2.8 → module frozen until 2.9/2.10/2.11/3.3: /me/shipments: container [E2E]', async ({ page }) => {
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
      // Data loading is finished when the indicator disappears.
      await expect(page.getByText(/^Завантаження/)).toHaveCount(0);

      expect(errors, `pageerror: ${errors.join(' | ')}`).toEqual([]);
    });
  }

  test.fixme('08-Q6 → task 6.2: /favorites API error is shown, not an empty state', async ({ page }) => {
    await page.route('**/api/v1/favorites/**', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"boom"}' }),
    );
    await page.goto('/me/favorites');
    await expect(page.getByRole('heading', { name: 'Обране', level: 1 })).toBeVisible();
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(page.getByText('Тут будуть збережені оголошення.')).toHaveCount(0);
  });
});

/** The same signed-in buyer, seen with other declared types: only the profile answer is changed. */
async function withProfile(page: Page, patch: Partial<User>) {
  await page.route('**/api/v1/auth/profile/', async (route) => {
    const response = await route.fetch();
    if (!response.ok()) return route.fulfill({ response });
    await route.fulfill({ response, json: { ...(await response.json()), ...patch } });
  });
}

const stackFlags = async (request: APIRequestContext) =>
  sectionFlags(await (await request.get('/api/v1/site-settings/')).json());

const GROUP_TITLES: Record<Exclude<CabinetGroupId, 'work'>, string> = {
  import: 'Пригон з США', ua: 'Авто в Україні', services: 'Мої послуги', repair: 'Ремонт і сервіс', account: 'Акаунт',
};

/** Titles of the open groups, top to bottom; a group whose modules are off on this stack is absent. */
async function expectedGroups(request: APIRequestContext, ids: (keyof typeof GROUP_TITLES)[]) {
  const flags = await stackFlags(request);
  const shown = { import: true, ua: flags.social || flags.lots, services: flags.services, repair: true, account: true };
  return ids.filter(id => shown[id]).map(id => GROUP_TITLES[id]);
}

test.describe('9.67: group order by account type', () => {
  test('pure function: «Робота» first, selected types next, «Акаунт» last', () => {
    const base = ['work', 'import', 'ua', 'services', 'repair', 'account'];
    expect(cabinetGroupOrder([])).toEqual(base);
    expect(cabinetGroupOrder(['private'])).toEqual(base);
    expect(cabinetGroupOrder(['master'])).toEqual(['work', 'services', 'import', 'ua', 'repair', 'account']);
    expect(cabinetGroupOrder(['dealer'])).toEqual(['work', 'ua', 'import', 'services', 'repair', 'account']);
    expect(cabinetGroupOrder(['importer'])).toEqual(base);
    expect(cabinetGroupOrder(['importer', 'dealer', 'master'])).toEqual(['work', 'services', 'ua', 'import', 'repair', 'account']);
  });
});

test.describe('9.67: cabinet by account type', () => {
  test.use({ storageState: storageStatePath('buyer') });
  const groupTitles = (page: Page) => page.getByRole('main').getByRole('heading', { level: 2 });

  test('regular person: no «Покупець» and no account-type line, default order', async ({ page, request }) => {
    await withProfile(page, { account_types: ['private'] });
    await page.goto('/me');
    await expect(groupTitles(page)).toHaveText(await expectedGroups(request, ['import', 'ua', 'services', 'repair', 'account']));
    await expect(page.getByText('Покупець', { exact: true })).toHaveCount(0);
    await expect(page.getByText(/Ви вказали/)).toHaveCount(0);
  });

  test('regular person: instead of master sections — one tile «Стати майстром»', async ({ page, request }) => {
    test.skip(!(await stackFlags(request)).services, 'Модуль майстрів вимкнений');
    await withProfile(page, { account_types: ['private'], has_master_profile: false });
    await page.goto('/me');
    const main = page.getByRole('main');
    await expect(main.getByRole('link', { name: /^Стати майстром/ })).toHaveAttribute('href', '/me/master');
    await expect(main.locator('a[href^="/me/master-requests"]')).toHaveCount(0);
    await expect(main.getByRole('link', { name: /^Профіль майстра/ })).toHaveCount(0);
    await expect(main.getByRole('link', { name: /^Мої заявки майстрам/ })).toBeVisible();
  });

  test('master profile without a mark in the account also opens master sections', async ({ page, request }) => {
    test.skip(!(await stackFlags(request)).services, 'Модуль майстрів вимкнений');
    await withProfile(page, { account_types: ['private'], has_master_profile: true });
    await page.goto('/me');
    const main = page.getByRole('main');
    await expect(main.getByRole('link', { name: /^Профіль майстра/ })).toBeVisible();
    await expect(main.getByRole('link', { name: /^Стати майстром/ })).toHaveCount(0);
    await expect(page.getByText(/Ви вказали/)).toHaveCount(0);
  });

  test('master: «Мої послуги» first, the line «Ви вказали» without a verification mark', async ({ page, request }) => {
    await withProfile(page, { account_types: ['master'] });
    await page.goto('/me');
    await expect(groupTitles(page)).toHaveText(await expectedGroups(request, ['services', 'import', 'ua', 'repair', 'account']));
    await expect(page.getByText('Ви вказали: майстер · Змінити')).toBeVisible();
    await expect(page.getByRole('main').getByRole('link', { name: 'Змінити' })).toHaveAttribute('href', '/me/profile');
    await expect(page.getByText(/✓/)).toHaveCount(0);
    // Selling is not this person's business, so it is folded, not removed.
    if ((await stackFlags(request)).social) {
      const listings = page.getByRole('main').getByRole('link', { name: /^Мої оголошення/ });
      await expect(listings).toBeHidden();
      await expect(page.getByRole('main').getByRole('link', { name: /^Повідомлення/ })).toBeVisible();
      await page.getByText('Інші розділи').click();
      await expect(listings).toBeVisible();
    }
  });

  test('several types: services, sales, import', async ({ page, request }) => {
    await withProfile(page, { account_types: ['importer', 'master', 'dealer'] });
    await page.goto('/me');
    await expect(groupTitles(page)).toHaveText(await expectedGroups(request, ['services', 'ua', 'import', 'repair', 'account']));
    await expect(page.getByText('Ви вказали: приганяю авто з-за кордону, майстер, продаю авто як бізнес')).toBeVisible();
  });

  test('dealer: line about closed posting only while it is closed, checkmark only after verification', async ({ page, request }) => {
    const { social } = await stackFlags(request);
    await withProfile(page, { account_types: ['dealer'], is_verified_dealer: false });
    await page.goto('/me');
    await expect(groupTitles(page)).toHaveText(await expectedGroups(request, ['ua', 'import', 'services', 'repair', 'account']));
    await expect(page.getByRole('main').getByRole('link', { name: 'Напишіть нам' })).toHaveCount(social ? 0 : 1);
    await expect(page.getByText('✓ Перевірений дилер')).toHaveCount(0);

    await page.unroute('**/api/v1/auth/profile/');
    await withProfile(page, { account_types: ['dealer'], is_verified_dealer: true });
    await page.reload();
    await expect(page.getByText('✓ Перевірений дилер')).toBeVisible();
  });

  for (const [type, items] of [['master', 1], ['private', 0]] as const) {
    test(`панель кабінету: «Заявки від клієнтів» для типу ${type}`, async ({ page, request, header }) => {
      test.skip(!(await stackFlags(request)).services, 'Модуль майстрів вимкнений');
      await withProfile(page, { account_types: [type] });
      await page.goto('/me');
      const menu = await header.openAccountMenu();
      await expect(menu.getByRole('link', { name: 'Кабінет', exact: true })).toBeVisible();
      await expect(menu.getByRole('link', { name: 'Заявки від клієнтів' })).toHaveCount(items);
    });
  }
});
