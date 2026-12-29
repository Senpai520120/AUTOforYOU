/**
 * E2E: badge "from @channel" (task 9.57): catalog card /ua and listing page.
 * Data: e2e_seed puts source_channel=afy_e2e_channel into the active [E2E] listing. The stack mode (C2C) is
 * read from the API.
 */
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] } });

const CHANNEL = 'afy_e2e_channel';
let c2c = false;
let listingId = 0;

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  c2c = (await (await ctx.get('/api/v1/site-settings/')).json()).c2c_enabled === true;
  if (c2c) {
    const body = await (await ctx.get('/api/v1/local/listings/?page_size=100')).json();
    const hit = (body.results as { id: number; source_channel?: string }[]).find((l) => l.source_channel === CHANNEL);
    listingId = hit?.id ?? 0;
  }
  await ctx.dispose();
});

test.describe('Badge "from @channel"', () => {
  test.beforeEach(async () => {
    test.skip(!c2c || !listingId, 'розділ оголошень вимкнено або немає seed-оголошення з каналом');
  });

  test('catalog: the card has a badge link to t.me with rel nofollow noopener', async ({ page }) => {
    await page.goto('/ua');
    const badge = page.getByTestId('channel-badge').first();
    await expect(badge).toBeVisible();
    await expect(badge).toHaveText(`від @${CHANNEL}`);
    await expect(badge).toHaveAttribute('href', `https://t.me/${CHANNEL}`);
    await expect(badge).toHaveAttribute('target', '_blank');
    const rel = (await badge.getAttribute('rel')) ?? '';
    expect(rel.split(/\s+/)).toEqual(expect.arrayContaining(['nofollow', 'noopener']));
  });

  test('listing page: the same badge, the seller\'s phone is absent', async ({ page }) => {
    await page.goto(`/local/${listingId}`);
    const badge = page.getByTestId('channel-badge');
    await expect(badge).toBeVisible();
    await expect(badge).toHaveAttribute('href', `https://t.me/${CHANNEL}`);
    await expect(page.locator('a[href^="tel:"]')).toHaveCount(0);
  });
});

// The /local/[id] page and the /ua catalog are rendered on the Next server: page.route does not replace the
// API response there.
// So invalid names are checked on the pure function from which the badge link is built.
test.describe('Badge "from @channel": building the link without a browser', () => {
  test('valid names give only https://t.me/<name>', async () => {
    const { channelUrl } = await import('../lib/channel');
    for (const ok of ['afy_news', 'A1b2c', 'a'.repeat(32)]) expect(channelUrl(ok)).toBe(`https://t.me/${ok}`);
  });

  test('empty and invalid values give no link', async () => {
    const { channelUrl } = await import('../lib/channel');
    const bad = ['', null, undefined, 'abcd', 'a'.repeat(33), '1abcde', 'javascript:alert(1)', 'evil.com/phish',
      '"><script>alert(1)</script>', 'https://t.me/abcde', '//evil.com', '@afy_news', 'afy news', 'afy_news\n',
      'абвгде', 'abc.def', 'afy-news'];
    for (const value of bad) expect(channelUrl(value as string | null | undefined), String(value)).toBeNull();
  });
});
