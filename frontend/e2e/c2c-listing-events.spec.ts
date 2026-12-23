/**
 * E2E: listing events (8.8). The counters are read only in the admin (covered by Django tests); here -
 * the page sends the view and survives its failure.
 */
import { test, expect } from './fixtures';

type Item = { id: number };

async function activeListingId(request: import('@playwright/test').APIRequestContext): Promise<number> {
  const body = await (await request.get('/api/v1/local/listings/?make=Skoda&model=Octavia')).json();
  expect((body.results as Item[]).length).toBeGreaterThan(0);
  return body.results[0].id;
}

test.describe('Listing events (8.8)', () => {
  test('success: opening the page sends one view', async ({ page }) => {
    const id = await activeListingId(page.request);
    const views: string[] = [];
    page.on('request', (r) => { if (r.url().endsWith(`/listings/${id}/view/`)) views.push(r.method()); });
    const answered = page.waitForResponse((r) => r.url().endsWith(`/listings/${id}/view/`));
    await page.goto(`/local/${id}`);
    expect((await answered).status()).toBe(204);
    expect(views).toEqual(['POST']);
  });

  test('bypass: a failed view request does not break the page', async ({ page }) => {
    const id = await activeListingId(page.request);
    await page.route('**/view/', (route) => route.abort());
    await page.goto(`/local/${id}`);
    await expect(page.getByRole('heading', { level: 1 })).toContainText('Skoda Octavia');
  });
});
