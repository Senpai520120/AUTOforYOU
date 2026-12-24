import { test, expect, storageStatePath } from './fixtures';

const PAGE = '/me/notifications/settings';

test.describe('Налаштування сповіщень (9.20)', () => {
  test.use({ storageState: storageStatePath('buyer') });
  test.describe.configure({ mode: 'serial' });

  test('перемикач групи зберігається після оновлення сторінки @mobile', async ({ page }) => {
    await page.goto('/me/notifications');
    await page.getByRole('link', { name: 'Налаштування', exact: true }).click();
    const site = page.getByRole('group', { name: 'Ціни в обраному' }).getByRole('checkbox', { name: 'На сайті' });
    const before = await site.isChecked();
    await site.setChecked(!before);
    await expect(page.getByText('Збережено.')).toBeVisible();
    await page.reload();
    await expect(site).toBeChecked({ checked: !before });
    await site.setChecked(before);
    await expect(page.getByText('Збережено.')).toBeVisible();
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(wide).toBeLessThanOrEqual(0);
  });

  test('тихі години: час зберігається, майже ціла доба не приймається', async ({ page }) => {
    await page.goto(PAGE);
    const quiet = page.getByRole('group', { name: 'Тихі години' });
    const on = quiet.getByRole('checkbox', { name: 'Увімкнути тихі години' });
    await on.setChecked(true);
    await expect(page.getByText('Збережено.')).toBeVisible();

    const saveTime = async (label: string, value: string) => {
      const answer = page.waitForResponse((r) => r.url().includes('/notifications/settings/') && r.request().method() === 'PATCH');
      await quiet.getByLabel(label, { exact: true }).fill(value);
      await quiet.getByLabel(label, { exact: true }).blur();
      return (await answer).status();
    };
    expect(await saveTime('З', '21:30')).toBe(200);
    expect(await saveTime('До', '21:20')).toBe(400);
    await expect(page.getByRole('main').getByRole('alert')).toBeVisible();

    await page.reload();
    await expect(quiet.getByLabel('З', { exact: true })).toHaveValue('21:30');
    await on.setChecked(false);
    await expect(page.getByText('Збережено.')).toBeVisible();
  });
});
