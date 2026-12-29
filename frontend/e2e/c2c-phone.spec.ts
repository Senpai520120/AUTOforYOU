/**
 * E2E: seller's phone (task 4.5a, 23-P30, F3.2).
 * E2E stack: C2C_ENABLED=true, captcha — honeypot (TURNSTILE_* empty), PHONE_LOG_IP_SALT set in .env.e2e.
 * Data — e2e_seed: active "[E2E] Skoda Octavia (active)" of seller with a number (the current number comes
 * from the cabinet).
 * The real daily guest limit (429) and the journal in the admin are checked by Django tests
 * (local_listings/tests_contact.py): on the e2e stack the limits are lifted by E2E_RELAX_THROTTLES, and
 * there is no moderator role.
 */
import type { APIRequestContext, Page, Request, Response } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

const GUEST = { cookies: [], origins: [] };

/**
 * The listing itself from e2e_seed (marker in the description): other specs of a full run create their own
 * «Skoda Octavia», and c2c-listing-form changes the number of this listing, so the current number is taken
 * from the seller's cabinet.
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

const isGuestContactPost = (id: number) => (r: Request) =>
  r.url().endsWith(`/api/v1/local/listings/${id}/contact/`) && r.method() === 'POST';
const guestContactResponse = (id: number) => (r: Response) => isGuestContactPost(id)(r.request());

async function openGuestCaptcha(page: Page, id: number) {
  await page.goto(`/local/${id}`);
  await page.getByRole('button', { name: 'Показати телефон' }).click();
  return page.getByRole('button', { name: 'Показати номер' });
}

test.describe('Phone: login (4.5a)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('success: buyer clicks «Показати телефон» — number visible, tel: link', async ({ page, api }) => {
    const { id, phone: PHONE } = await seededListing(api);
    await page.goto(`/local/${id}`);
    await page.getByRole('button', { name: 'Показати телефон' }).click();
    await expect(page.getByRole('link', { name: PHONE })).toHaveAttribute('href', `tel:${PHONE}`);
  });
});

test.describe('Phone: guest after captcha (4.5a, F3.2)', () => {
  test.use({ storageState: GUEST });

  test('success: guest passes the check and sees the number without logging in', async ({ page, api }) => {
    const { id, phone: PHONE } = await seededListing(api);
    const reveal = await openGuestCaptcha(page, id);
    // honeypot: the button is active only after a minimal fill time
    await expect(reveal).toBeEnabled({ timeout: 10_000 });
    const response = page.waitForResponse(guestContactResponse(id));
    await reveal.click();
    expect((await response).status()).toBe(200);
    await expect(page.getByRole('link', { name: PHONE })).toHaveAttribute('href', `tel:${PHONE}`);
  });

  test('bypass: no number in the page HTML, and no request goes out before the check', async ({ page, api }) => {
    const { id, phone: PHONE } = await seededListing(api);
    const html = await (await page.request.get(`/local/${id}`)).text();
    expect(html).not.toContain(PHONE);
    expect(html).not.toContain(PHONE.replace(/\D/g, '').slice(-9));

    await expectNoRequest(page, isGuestContactPost(id), async () => {
      const reveal = await openGuestCaptcha(page, id);
      await expect(reveal).toBeDisabled(); // no captcha token yet
    }, 1500);
    await expect(page.getByText(PHONE)).toHaveCount(0);
  });

  test('bypass: filled honeypot field — check error, number not shown', async ({ page, api }) => {
    const { id, phone: PHONE } = await seededListing(api);
    const reveal = await openGuestCaptcha(page, id);
    // First the captcha is ready (config loaded, honeypot field mounted), otherwise the value is lost when the
    // field is replaced.
    await expect(reveal).toBeEnabled({ timeout: 10_000 });
    // A bot fills the hidden field; a human does not see it.
    const honeypot = page.locator('input[name="website"]');
    await honeypot.fill('http://spam', { force: true });
    await expect(honeypot).toHaveValue('http://spam');
    const response = page.waitForResponse(guestContactResponse(id));
    await reveal.click();
    expect((await response).status()).toBe(400);
    await expect(page.getByTestId('guest-phone').getByRole('alert')).toHaveText('Не вдалося пройти перевірку. Спробуйте ще раз.');
    await expect(page.getByText(PHONE)).toHaveCount(0);
  });

  test('limit: 429 from the server — text about the daily limit, number not shown', async ({ page, api }) => {
    const { id, phone: PHONE } = await seededListing(api);
    await page.route(`**/api/v1/local/listings/${id}/contact/`, (route) => route.request().method() === 'POST'
      ? route.fulfill({
        status: 429, contentType: 'application/json',
        body: JSON.stringify({ detail: 'Ліміт переглядів телефонів на сьогодні вичерпано' }),
      })
      : route.continue());
    const reveal = await openGuestCaptcha(page, id);
    await expect(reveal).toBeEnabled({ timeout: 10_000 });
    await reveal.click();
    await expect(page.getByTestId('guest-phone').getByRole('alert')).toHaveText('Ліміт переглядів телефонів на сьогодні вичерпано');
    await expect(page.getByText(PHONE)).toHaveCount(0);
  });
});
