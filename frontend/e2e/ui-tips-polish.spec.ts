/**
 * E2E: task 10.36 - password rules, broker list, menu button, ad form steps, search suggestions.
 */
import { test, expect, storageStatePath } from './fixtures';

test.describe('10.36 cabinet', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('password rules are shown before typing on the security page', async ({ page }) => {
    await page.goto('/me/security');
    await expect(page.getByTestId('password-rules').locator('[data-ok="false"]')).toHaveCount(3);
    await expect(page.getByLabel('Новий пароль', { exact: true })).toHaveAccessibleDescription(/Щонайменше 8 символів/);
  });
});

test.describe('10.36 broker on a phone', () => {
  test.use({ storageState: storageStatePath('broker'), viewport: { width: 390, height: 844 } });

  test('@mobile an empty filtered list resets the filters, no horizontal scroll', async ({ page }) => {
    await page.goto('/broker/leads?utm_source=e2e-no-such-source');
    await page.getByRole('button', { name: 'Скинути фільтри' }).click();
    await expect(page).toHaveURL(/\/broker\/leads$/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });
});

test.describe('10.36 header on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('@mobile the menu button has a visible name', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('button', { name: 'Меню' })).toHaveText('Меню');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });
});

test.describe('9.10 actions of an ad', () => {
  test.use({ storageState: storageStatePath('dealer') });

  test('the heart explains itself on hover; sharing and complaining stand in one row', async ({ page, api }) => {
    const seller = await api('seller');
    const body = await (await seller.get('/api/v1/local/my-listings/')).json();
    const items: { id: number; description: string }[] = Array.isArray(body) ? body : body.results;
    const listing = items.find((l) => l.description.startsWith('[E2E] Skoda Octavia'));
    if (!listing) throw new Error('e2e_seed: no active ad of the seller');
    await page.goto(`/local/${listing.id}`);

    const hint = page.getByTestId('heart-hint');
    await expect(hint).toBeHidden();
    await page.getByRole('button', { name: /^(Додати в обране|Прибрати з обраного)$/ }).hover();
    await expect(hint).toBeVisible();

    const share = await page.getByRole('button', { name: 'Поділитися', exact: true }).boundingBox();
    const report = await page.getByRole('button', { name: 'Поскаржитися', exact: true }).boundingBox();
    expect(report?.y).toBe(share?.y);
    expect(report?.height).toBe(share?.height);
  });
});

test.describe('10.36 long ad form', () => {
  test.use({ storageState: storageStatePath('seller'), viewport: { width: 390, height: 844 } });

  test('@mobile the steps show the current and the filled stage', async ({ page }) => {
    await page.goto('/local/new');
    const steps = page.getByRole('navigation', { name: 'Кроки оголошення' });
    await expect(steps.getByRole('link', { name: 'Авто' })).toHaveAttribute('aria-current', 'step');

    await page.getByLabel('Ціна *').focus();
    await expect(steps.getByRole('link', { name: 'Ціна і місто' })).toHaveAttribute('aria-current', 'step');

    await expect(steps.getByRole('link', { name: 'Контакти й правила (заповнено)' })).toHaveCount(0);
    await page.getByLabel(/Погоджуюсь з/).check();
    await page.getByLabel(/Авто не в розшуку/).check();
    await expect(steps.getByRole('link', { name: 'Контакти й правила (заповнено)' })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });
});

test.describe('10.36 catalog search', () => {
  test('suggests makes, then the models of the typed make', async ({ page }) => {
    await page.goto('/ua');
    const search = page.getByLabel('Пошук', { exact: true });
    const options = page.getByRole('listbox', { name: 'Підказки' }).getByRole('option');
    await search.focus();
    await expect(options).toHaveCount(0);
    await search.fill('Sko');
    await expect(page.getByRole('option', { name: 'Skoda', exact: true })).toBeVisible();
    await search.fill('Skoda ');
    await expect(page.getByRole('option', { name: 'Skoda Octavia', exact: true })).toBeVisible();
  });
});

test.describe('10.36 broker summary', () => {
  test.use({ storageState: storageStatePath('broker') });

  test('the number of new requests is the headline of the list', async ({ page }) => {
    await page.goto('/broker/leads');
    await expect(page.getByTestId('new-count')).toHaveText(/^\d+(нова заявка|нові заявки|нових заявок)$/);
  });
});
