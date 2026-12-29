/**
 * E2E: access rights (task 1.11). The owner sees their own; a guest and a third party do not.
 * Data — e2e_seed: buyer↔seller dialog, seller's listing. Third party — dealer.
 */
import { test, expect, storageStatePath } from './fixtures';

const ME_PATHS = [
  '/me',
  '/me/messages',
  '/me/deals',
  '/me/local-listings',
  '/me/calculations',
  // '/me/shipments' — module frozen (2.8): the page answers 404 instead of redirecting to /login.
  '/me/favorites',
  '/me/notifications',
  '/me/saved-searches',
  '/me/security',
  '/me/telegram',
  '/me/trusted-shops',
  '/me/leads',
];

test.describe('Guest on /me/* pages', () => {
  test.use({ storageState: { cookies: [], origins: [] } });
  for (const path of ME_PATHS) {
    test(`${path} → /login`, async ({ page }) => {
      await page.goto(path);
      await expect(page).toHaveURL(/\/login/);
    });
  }
});

test.describe('owner sees their own', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('buyer: dialog with seller and settlements/deals open', async ({ page }) => {
    await page.goto('/me/messages');
    await page.getByRole('button', { name: /Користувач/ }).filter({ hasText: 'Skoda Octavia' }).click();
    await expect(page.getByText('[E2E] Здравствуйте!').last()).toBeVisible();
    await page.goto('/me/deals');
    await expect(page.getByRole('heading', { name: 'Мої угоди' })).toBeVisible();
    await page.goto('/me/calculations');
    await expect(page.getByRole('heading', { name: 'Мої розрахунки' })).toBeVisible();
  });
});

test.describe('third party does not see or change someone else\'s data', () => {
  test('dealer opens the buyer↔seller dialog: error, no correspondence text', async ({ browser, api }) => {
    const convs = await (await api('buyer')).get('/api/v1/messages/conversations/');
    expect(convs.status()).toBe(200);
    const convId = (await convs.json()).results[0].id;  // 4.7: list is paginated

    const ctx = await browser.newContext({ storageState: storageStatePath('dealer') });
    const page = await ctx.newPage();
    await page.goto(`/me/messages?conv=${convId}`);
    await expect(page.getByText('Немає доступу до цієї розмови')).toBeVisible();  // 4.7
    await expect(page.getByText('[E2E] Здравствуйте!')).toHaveCount(0);
    await ctx.close();
  });

  test('API: PATCH of someone else\'s active listing — 403, GET saved-search — 405, DELETE — 404', async ({ api }) => {
    const seller = await api('seller');
    const mine = await (await seller.get('/api/v1/local/my-listings/')).json();
    const listings = mine.results ?? mine;
    const listing = listings.find((l: { status: string }) => l.status === 'active') ?? listings[0];
    expect(listing.status).toBe('active');
    const created = await seller.post('/api/v1/saved-searches/', {
      data: { name: 'authz e2e', filters: { make: 'Skoda' } },
    });
    expect(created.status()).toBe(201);
    const searchId = (await created.json()).id;

    const dealer = await api('dealer');
    const patch = await dealer.patch(`/api/v1/local/listings/${listing.id}/`, { data: { description: 'чуже' } });
    expect(patch.status()).toBe(403);
    const after = await (await seller.get(`/api/v1/local/listings/${listing.id}/`)).json();
    expect(after.description).toBe(listing.description);
    const get = await dealer.get(`/api/v1/saved-searches/${searchId}/`);
    expect(get.status()).toBe(405);
    const del = await dealer.delete(`/api/v1/saved-searches/${searchId}/`);
    expect(del.status()).toBe(404);

    expect((await seller.delete(`/api/v1/saved-searches/${searchId}/`)).status()).toBe(204);
  });
});
