/**
 * E2E: bottom action bar on a mobile C2C listing card (task 6.6).
 * Projects mobile-chrome (Pixel 7) and mobile-safari (iPhone 13) - tag @mobile; desktop - a separate test
 * without the tag.
 * E2E stack: C2C_ENABLED=true, honeypot captcha. Data - e2e_seed: active «Skoda Octavia» of the seller
 * with number +380671112233. The "lot card" branch is not checked: the catalog is frozen (2.8).
 */
import type { APIRequestContext, Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

const GUEST = { cookies: [], origins: [] };

/**
 * The listing itself from e2e_seed (marker in the description): other specs of the full run create their own
 * «Skoda Octavia»,
 * and c2c-listing-form changes the number of this listing - so we take the current number from the seller's
 * account.
 */
async function seededListing(api: (role: 'seller') => Promise<APIRequestContext>): Promise<{ id: number; phone: string }> {
  const seller = await api('seller');
  const body = await (await seller.get('/api/v1/local/my-listings/')).json();
  const items: { id: number; description: string }[] = Array.isArray(body) ? body : body.results;
  const found = items.find((l) => l.description.startsWith('[E2E] Skoda Octavia (active)'));
  if (!found) throw new Error('e2e_seed: немає active-оголошення Skoda Octavia');
  const detail = await (await seller.get(`/api/v1/local/my-listings/${found.id}/`)).json();
  if (!detail.contact_phone) throw new Error('e2e_seed: у оголошення немає номера');
  return { id: found.id, phone: detail.contact_phone };
}

const bar = (page: Page) => page.getByRole('navigation', { name: 'Дії з оголошенням' });

test.describe('Mobile panel: guest @mobile', () => {
  test.use({ storageState: GUEST });

  test('«Подзвонити» opens the same captcha, after the check the button becomes tel: @mobile', async ({ page, api }) => {
    const { id, phone: PHONE } = await seededListing(api);
    await page.goto(`/local/${id}`);
    await expect(bar(page)).toBeVisible();
    await bar(page).getByRole('button', { name: /Подзвонити/ }).click();
    const reveal = page.getByTestId('guest-phone').getByRole('button', { name: 'Показати номер' });
    await expect(reveal).toBeVisible();
    await expect(page.getByTestId('guest-phone')).toHaveCount(1); // one captcha, not two
    await expect(reveal).toBeEnabled({ timeout: 10_000 });
    await reveal.click();
    await expect(bar(page).getByRole('link', { name: 'Подзвонити' })).toHaveAttribute('href', `tel:${PHONE}`);
  });

  test('limit 429: the number is not shown, limit text, the panel button stays a button @mobile', async ({ page, api }) => {
    const { id, phone: PHONE } = await seededListing(api);
    await page.route(`**/api/v1/local/listings/${id}/contact/`, (route) => route.request().method() === 'POST'
      ? route.fulfill({
        status: 429, contentType: 'application/json',
        body: JSON.stringify({ detail: 'Ліміт переглядів телефонів на сьогодні вичерпано' }),
      })
      : route.continue());
    await page.goto(`/local/${id}`);
    await bar(page).getByRole('button', { name: /Подзвонити/ }).click();
    const reveal = page.getByTestId('guest-phone').getByRole('button', { name: 'Показати номер' });
    await expect(reveal).toBeEnabled({ timeout: 10_000 });
    await reveal.click();
    await expect(page.getByTestId('guest-phone').getByRole('alert')).toHaveText('Ліміт переглядів телефонів на сьогодні вичерпано');
    await expect(page.getByText(PHONE)).toHaveCount(0);
    await expect(bar(page).getByRole('link', { name: 'Подзвонити' })).toHaveCount(0);
  });

  test.describe('with a cookie banner', () => {
    test.use({ cookieBanner: true });

    test('cookie banner: the panel is above it and clickable, after a choice it moves to the bottom @mobile', async ({ page, api }) => {
      const { id } = await seededListing(api);
      await page.goto(`/local/${id}`);
      const banner = page.getByRole('dialog', { name: 'Налаштування файлів cookie' });
      // Enabled = hydrated: only then does the bar move above the banner.
      await expect(banner.getByRole('button', { name: 'Лише необхідні' })).toBeEnabled();
      await expect(bar(page)).toBeVisible();
      const barBox = (await bar(page).boundingBox())!;
      const bannerBox = (await banner.boundingBox())!;
      expect(barBox.y + barBox.height).toBeLessThanOrEqual(bannerBox.y + 1);
      // the panel button is not covered: the element at its center is inside the panel
      const call = bar(page).getByRole('button', { name: /Подзвонити/ });
      const c = (await call.boundingBox())!;
      const hit = await page.evaluate(([x, y]) => !!document.elementFromPoint(x, y)?.closest('[data-testid="mobile-action-bar"]'),
        [c.x + c.width / 2, c.y + c.height / 2]);
      expect(hit).toBe(true);

      await banner.getByRole('button', { name: 'Лише необхідні' }).click();
      await expect(banner).toBeHidden();
      const viewport = page.viewportSize()!;
      await expect.poll(async () => {
        const b = (await bar(page).boundingBox())!;
        return Math.round(viewport.height - (b.y + b.height));
      }).toBeLessThanOrEqual(1);
    });
  });

  test('no horizontal scroll and buttons not smaller than 44 px @mobile', async ({ page, api }) => {
    const { id } = await seededListing(api);
    await page.goto(`/local/${id}`);
    await expect(bar(page)).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    for (const el of await bar(page).locator('a, button').all()) {
      expect((await el.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    }
  });
});

test.describe('Mobile panel: buyer @mobile', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('«Подзвонити» — the number right away; a 500 from the counter does not interfere @mobile', async ({ page, api }) => {
    const bodies: unknown[] = [];
    await page.route('**/api/v1/metrics/event/', (route) => {
      bodies.push(route.request().postDataJSON());
      return route.fulfill({ status: 500, body: '' });
    });
    const { id, phone: PHONE } = await seededListing(api);
    await page.goto(`/local/${id}`);
    await bar(page).getByRole('button', { name: /Подзвонити/ }).click();
    await expect(bar(page).getByRole('link', { name: 'Подзвонити' })).toHaveAttribute('href', `tel:${PHONE}`);
    // a counter without PII: exactly the key, without the number and the listing id
    await expect.poll(() => bodies).toContainEqual({ key: 'mobile_bar_click' });
    for (const b of bodies) expect(Object.keys(b as object)).toEqual(['key']);
  });

  test('«Написати» opens the dialog over the panel; focus in the field hides the panel @mobile', async ({ page, api }) => {
    const { id } = await seededListing(api);
    await page.goto(`/local/${id}`);
    await bar(page).getByRole('button', { name: 'Написати' }).click();
    const field = page.getByLabel('Ваше перше повідомлення');
    await expect(field).toBeVisible();
    // the dialog is full-screen, not squeezed into the panel
    const dialogBox = (await page.getByRole('dialog').locator('..').boundingBox())!; // modal backdrop
    expect(dialogBox.height).toBeGreaterThan(page.viewportSize()!.height / 2);
    await field.focus();
    await expect(bar(page)).toBeHidden();
    await field.blur();
    await expect(bar(page)).toBeVisible();
    // the modal is above the panel: the panel's point is covered by the modal backdrop
    const b = (await bar(page).boundingBox())!;
    const coveredByModal = await page.evaluate(([x, y]) => !document.elementFromPoint(x, y)?.closest('[data-testid="mobile-action-bar"]'),
      [b.x + 10, b.y + b.height / 2]);
    expect(coveredByModal).toBe(true);
  });
});

test.describe('Mobile panel: owner @mobile', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('on your own listing there is no panel @mobile', async ({ page, api }) => {
    const { id } = await seededListing(api);
    await page.goto(`/local/${id}`);
    await expect(page.getByRole('link', { name: 'Редагувати' })).toBeVisible();
    await expect(bar(page)).toHaveCount(0);
  });
});

test.describe('Mobile panel: desktop', () => {
  test.use({ storageState: GUEST });

  test('the panel is not shown on desktop', async ({ page, api }) => {
    const { id } = await seededListing(api);
    await page.goto(`/local/${id}`);
    await expect(page.getByRole('button', { name: 'Показати телефон' })).toBeVisible();
    await expect(bar(page)).toBeHidden();
  });
});
