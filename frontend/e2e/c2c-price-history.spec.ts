/**
 * E2E: price history and the "price reduced" badge (task 9.7).
 * The e2e stack runs with C2C_ENABLED=true. Only approved prices are public, so every price is approved in
 * turn.
 * The rules of the badge itself are covered by local_listings/tests_price_history.py.
 */
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { approveInAdmin } from './helpers/moderation';
import { publishedWithPrices, reprice } from './helpers/priced-listing';

/** The badge of the opened ad: cards of similar ads on the same page have badges of their own. */
const ownBadge = (page: Page) => page.getByTestId('price-drop').and(page.locator(':not(article *)'));

test.describe('Price history (9.7)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('success: after a reduction there is a badge on the card and on the page, and the price history', async ({ browser, page, api }) => {
    test.slow(); // several moderator logins
    // The badge needs a drop of at least 3%.
    const id = await publishedWithPrices(browser, await api('seller'), ['431000', '411000']);

    await page.goto(`/local/${id}`);
    await expect(ownBadge(page)).toHaveText('ціну знижено');
    const history = page.getByTestId('price-history');
    await history.getByText('Історія ціни').click();
    await expect(history.getByRole('row')).toHaveCount(3);
    await expect(history.getByRole('row').nth(1)).toContainText(/411\s000 USD/);
    await expect(history.getByRole('row').nth(2)).toContainText(/431\s000 USD/);

    await page.goto('/ua?price_min=410000&price_max=412000&price_currency=USD');
    await expect(page.locator('article', { has: page.locator(`a[href="/local/${id}"]`) }).getByTestId('price-drop')).toBeVisible();
  });

  test('bypass: a price changed before approval does not become a discount', async ({ browser, page, api }) => {
    const seller = await api('seller');
    const id = await publishedWithPrices(browser, seller, ['461000']);
    await reprice(seller, id, '475000'); // waits for the moderator and is never approved
    await reprice(seller, id, '461000');
    await approveInAdmin(browser, id);

    await page.goto(`/local/${id}`);
    await expect(page.getByRole('heading', { level: 1 })).toContainText('Fabia');
    await expect(page.getByTestId('price-history')).toHaveCount(0);
    await expect(ownBadge(page)).toHaveCount(0);
  });

  test('bypass: raised and then returned the price — this is not a discount', async ({ browser, page, api }) => {
    test.slow();
    const id = await publishedWithPrices(browser, await api('seller'), ['441000', '452000', '441000']);
    await page.goto(`/local/${id}`);
    await expect(page.getByTestId('price-history')).toBeVisible();
    await expect(ownBadge(page)).toHaveCount(0);
  });
});
