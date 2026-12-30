/**
 * E2E: listing form of a private seller (task 4.2; 23-P28, 23-P31, 23-P32).
 * E2E stack: C2C_ENABLED=true, C2C_PUBLIC_POSTING_ENABLED=true (.env.e2e). Data — e2e_seed:
 * the seller has an active "[E2E] Skoda Octavia (active)"; buyer is a third-party user.
 */
import path from 'path';
import type { APIRequestContext, Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { fillContactPhone, SELLER_VERIFIED_PHONE, fillSpecs } from './helpers/listing-form';

const FIXTURES = path.join(__dirname, 'fixtures');

type OwnListing = { id: number; status: string; description: string; contact_phone: string | null };

async function sellerActiveListing(request: APIRequestContext): Promise<OwnListing> {
  const resp = await request.get('/api/v1/local/my-listings/');
  expect(resp.status()).toBe(200);
  const body = await resp.json();
  const items: OwnListing[] = Array.isArray(body) ? body : body.results;
  const found = items.find(l => l.description.startsWith('[E2E] Skoda Octavia'));
  if (!found) throw new Error('e2e_seed: немає active-оголошення продавця');
  return found;
}

async function fillRequired(page: Page) {
  await page.getByLabel('Марка').fill('Skoda');
  await page.getByLabel('Модель').fill('Fabia');
  await page.getByLabel('Рік').fill('2019');
  await page.getByLabel('Пробіг, км').fill('90000');
  await fillSpecs(page);
  await page.getByLabel('Ціна').fill('12000');
  // 8.2: locality — by search, the region is filled in automatically
  await page.getByRole('combobox', { name: 'Населений пункт *' }).fill('Вінниц');
  await page.getByRole('option', { name: /^Вінниця/ }).click();
  await page.getByLabel('Опис').fill('[E2E] Звичайний опис без контактів');
  // 10.23: for a confirmed owner the field is read-only (the server fills in the number)
  await fillContactPhone(page, '+380501112233');
  // 8.5: two checkboxes — the rules and «not wanted, not pledged»
  await page.getByRole('checkbox', { name: /правилами/ }).check();
  await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
}

test.describe('Listing form (4.2): seller', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('success: submission with 2 photos → "sent to moderation", «На модерації» in the cabinet', async ({ page }) => {
    await page.goto('/local/new');
    await fillRequired(page);
    await page.locator('input[type=file]').setInputFiles([
      path.join(FIXTURES, 'car-1.jpg'), path.join(FIXTURES, 'car-2.jpg'),
    ]);
    await expect(page.getByText(/^2\/\d+ ·/)).toBeVisible();
    await page.getByRole('button', { name: 'Надіслати на модерацію' }).click();
    await expect(page.getByRole('heading', { name: 'Оголошення надіслано на модерацію' })).toBeVisible();
    await page.goto('/me/local-listings');
    await expect(page.getByText('Skoda Fabia 2019').first()).toBeVisible();
    await expect(page.getByText('На модерації').first()).toBeVisible();
  });

  test('bypass: .gif is not accepted, upload request not sent', async ({ page }) => {
    const uploads: string[] = [];
    page.on('request', r => { if (r.url().includes('/images/')) uploads.push(r.url()); });
    await page.goto('/local/new');
    await page.locator('input[type=file]').setInputFiles({
      name: 'anim.gif', mimeType: 'image/gif', buffer: Buffer.from('GIF89a\x01\x00\x01\x00\x00\x00\x00;'),
    });
    await expect(page.getByRole('alert').filter({ hasText: 'непідтримуваний формат' })).toBeVisible();
    expect(uploads).toHaveLength(0);
  });

  test('bypass: file larger than the limit from /local/config/ is not accepted', async ({ page, request }) => {
    const config = await (await request.get('/api/v1/local/config/')).json();
    await page.goto('/local/new');
    const big = Buffer.alloc(Math.ceil(config.photo_max_size_mb * 1024 * 1024) + 1024, 0);
    await page.locator('input[type=file]').setInputFiles({ name: 'big.jpg', mimeType: 'image/jpeg', buffer: big });
    await expect(page.getByRole('alert').filter({ hasText: `більший за ${config.photo_max_size_mb} МБ` })).toBeVisible();
  });

  test('10.23: phone is read-only — confirmed number and a hint about /unlink', async ({ page }) => {
    const listing = await sellerActiveListing(page.request);
    await page.goto(`/local/${listing.id}/edit`);
    const phone = page.getByLabel('Контактний телефон');
    await expect(phone).toHaveValue(SELLER_VERIFIED_PHONE);
    await expect(phone).not.toBeEditable();
    await expect(page.getByTestId('phone-hint')).toContainText('/unlink');
  });

  test('bypass: PATCH with someone else\'s number is ignored — response and buyer show it confirmed, status "active"', async ({ api, browser }) => {
    const seller = await api('seller');
    const listing = await sellerActiveListing(seller);
    const patched = await seller.patch(`/api/v1/local/listings/${listing.id}/`, { data: { contact_phone: '+380671234567' } });
    expect(patched.status()).toBe(200);
    expect((await patched.json()).contact_phone).toBe(SELLER_VERIFIED_PHONE);
    const after = await (await seller.get(`/api/v1/local/my-listings/${listing.id}/`)).json();
    expect(after.status).toBe('active');
    expect(after.contact_phone).toBe(SELLER_VERIFIED_PHONE);

    const buyer = await browser.newContext({ storageState: storageStatePath('buyer') });
    const contact = await buyer.request.get(`/api/v1/local/listings/${listing.id}/contact/`);
    expect(contact.status()).toBe(200);
    expect((await contact.json()).contact_phone).toBe(SELLER_VERIFIED_PHONE);
    await buyer.close();
  });

  test.fixme('4.2 → separate e2e stack, ANTISPAM_MODE=hard: phone in description → error under «Опис», no success screen', async () => {});
  test.fixme('4.2 → repeated complaint (23-P36): the server text in the modal, not "Не вдалося подати скаргу"', async () => {});
});

test.describe('Listing form: unsaved changes', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('cancel asks only when something was typed, and closing the page is held back too', async ({ page }) => {
    await page.goto('/me/local-listings');
    await page.goto('/local/new');
    const description = page.getByLabel('Опис', { exact: true });
    await expect(description).toBeVisible();
    await description.fill('[E2E] незбережений опис');

    const asked: string[] = [];
    page.on('dialog', (dialog) => { asked.push(dialog.type()); void dialog.dismiss(); });
    await page.close({ runBeforeUnload: true });
    await expect.poll(() => asked).toEqual(['beforeunload']);

    await page.getByRole('button', { name: 'Скасувати', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Вийти без збереження?' });
    await dialog.getByRole('button', { name: 'Залишитися' }).click();
    await expect(description).toHaveValue('[E2E] незбережений опис');
    await page.getByRole('button', { name: 'Скасувати', exact: true }).click();
    await dialog.getByRole('button', { name: 'Вийти' }).click();
    await expect(page).toHaveURL(/\/me\/local-listings$/);
    expect(asked).toEqual(['beforeunload']);
  });

  test('an untouched form is left without a question', async ({ page }) => {
    await page.goto('/me/local-listings');
    await page.goto('/local/new');
    await page.getByRole('button', { name: 'Скасувати', exact: true }).click();
    await expect(page).toHaveURL(/\/me\/local-listings$/);
  });
});

test.describe('Listing form (4.2): third party', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('an edit address that is not a number says «not found» instead of loading for ever', async ({ page }) => {
    await page.goto('/local/abc/edit');
    await expect(page.getByText('Оголошення не знайдено або ви не власник')).toBeVisible();
  });

  test('bypass: buyer on /edit of someone else\'s listing sees "not the owner", no fields', async ({ page, browser }) => {
    const seller = await browser.newContext({ storageState: storageStatePath('seller') });
    const listing = await sellerActiveListing(seller.request);
    await seller.close();
    await page.goto(`/local/${listing.id}/edit`);
    await expect(page.getByText('Оголошення не знайдено або ви не власник')).toBeVisible();
    await expect(page.getByLabel('Марка')).toHaveCount(0);
  });
});
