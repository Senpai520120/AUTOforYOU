import { test, expect, storageStatePath } from './fixtures';

const CLOSED = 'Оптові лоти доступні перевіреним дилерам';

test.describe('Ролі і права (1.2)', () => {
  // The section is off in the usual e2e stack: these run only with B2B_ENABLED=true.
  test.describe('оптові лоти', () => {
    test.beforeEach(async ({ request }) => {
      const settings = await (await request.get('/api/v1/site-settings/')).json();
      test.skip(!settings.b2b_enabled, 'B2B_ENABLED is off');
    });

    test.describe('верифікований дилер', () => {
      test.use({ storageState: storageStatePath('dealer') });
      test('бачить розділ і шлях назад до кабінету', async ({ page }) => {
        const board = page.waitForResponse((r) => r.url().includes('/api/v1/b2b/board/'));
        await page.goto('/b2b');
        expect((await board).status()).toBe(200);
        await expect(page.getByRole('heading', { level: 1, name: 'Оптові лоти' })).toBeVisible();
        await expect(page.getByText(CLOSED)).toHaveCount(0);
        await page.getByRole('link', { name: '← Кабінет' }).click();
        await expect(page).toHaveURL(/\/me$/);
      });
    });

    // Neither a self-made «admin» role (09-S2) nor is_staff of a broker (1.2b) opens the section.
    for (const role of ['fakeadmin', 'broker'] as const) {
      test.describe(role, () => {
        test.use({ storageState: storageStatePath(role) });
        test('розділ закрито, у меню його немає', async ({ page, header }) => {
          await page.goto('/b2b');
          await expect(page.getByText(CLOSED)).toBeVisible();
          const menu = await header.openAccountMenu();
          await expect(menu.getByRole('menuitem', { name: 'Кабінет' })).toBeVisible();
          await expect(menu.getByRole('menuitem', { name: 'Оптові лоти' })).toHaveCount(0);
        });
      });
    }
  });

  test.describe('брокер', () => {
    test.use({ storageState: storageStatePath('broker') });
    test('у /me мітка «Брокер» і вхід в адмін-панель', async ({ page }) => {
      await page.goto('/me');
      await expect(page.getByText('Брокер', { exact: true })).toBeVisible();
      await page.getByRole('link', { name: /^Адмін-панель/ }).click();
      await expect(page).toHaveURL(/\/admin\/login\//);
    });
  });

  test.describe('роль admin без is_staff', () => {
    test.use({ storageState: storageStatePath('fakeadmin') });
    test('у /me немає входу в адмін-панель', async ({ page }) => {
      await page.goto('/me');
      await expect(page.getByRole('link', { name: /^Мої розрахунки/ })).toBeVisible();
      await expect(page.getByRole('link', { name: /^Адмін-панель/ })).toHaveCount(0);
    });
  });

  test('на формі реєстрації немає вибору ролі', async ({ page }) => {
    await page.goto('/register');
    await expect(page.getByLabel(/Погоджуюсь з/)).toBeVisible();
    // The only list of the form is the country code of the phone.
    await expect(page.getByRole('combobox')).toHaveCount(1);
    await expect(page.getByRole('combobox', { name: 'Код країни' })).toBeVisible();
    await expect(page.getByText('Перекупник')).toHaveCount(0);
  });
});
