/**
 * E2E: «Мої скарги» (ROADMAP 9.40) і причина «Підозра на розшук або заставу» (9.28).
 * Дані — e2e_seed: active «[E2E] Skoda Octavia» продавця seller; скаржиться dealer.
 */
import { test, expect, storageStatePath } from './fixtures';

test.describe('Мої скарги (9.40)', () => {
  test.use({ storageState: storageStatePath('dealer') });

  test('скарга з причиною про розшук зʼявляється в кабінеті як нова', async ({ page, api }) => {
    const seller = await api('seller');
    const body = await (await seller.get('/api/v1/local/my-listings/')).json();
    const items: { id: number; description: string }[] = Array.isArray(body) ? body : body.results;
    const listing = items.find((l) => l.description.startsWith('[E2E] Skoda Octavia'));
    if (!listing) throw new Error('e2e_seed: немає active-оголошення продавця');

    await page.goto(`/local/${listing.id}`);
    await page.getByRole('button', { name: 'Поскаржитися', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Поскаржитися' });
    await dialog.getByLabel('Причина').selectOption({ label: 'Підозра на розшук або заставу' });
    const response = page.waitForResponse(
      (r) => r.url().endsWith('/api/v1/reports/') && r.request().method() === 'POST');
    await dialog.getByRole('button', { name: 'Подати скаргу' }).click();
    expect((await response).status()).toBe(201);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/me/complaints');
    const row = page.getByRole('listitem').filter({ hasText: 'Підозра на розшук або заставу' });
    await expect(row).toContainText('Нова: ще не перевірена');
    await expect(row.getByRole('link', { name: /^Оголошення: / })).toHaveAttribute('href', `/local/${listing.id}`);
    await expect.poll(() => page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  });
});
