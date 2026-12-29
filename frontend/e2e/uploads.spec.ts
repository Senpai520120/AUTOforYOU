/**
 * E2E: safe photo upload (task 1.10).
 *
 * - Success: the seller uploads a JPEG with GPS to their listing; the photo appears, the file is served
 *   with a uuid name, `nosniff` and without EXIF.
 * - Bypass: HTML renamed to .jpg, and a file over the limit - a visible error, the photo is not added;
 *   a tracking photo without authorization is unavailable neither via the API nor directly from /media/.
 */
import fs from 'fs';
import path from 'path';
import type { APIRequestContext, Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

const GPS_PHOTO = path.join(__dirname, 'fixtures', 'car-gps.jpg');
const EXIF_MARKER = Buffer.from('Exif\0\0', 'binary');
// The default limit is 8 MB (UPLOAD_IMAGE_MAX_SIZE_MB; .env.e2e does not change it).
const OVER_LIMIT_BYTES = 9 * 1024 * 1024;

type Img = { id: number; image: string | null };
type Listing = { id: number; make: string; model: string; status?: string; images?: Img[] };

test.describe('Listing photo: seller', () => {
  test.use({ storageState: storageStatePath('seller') });

  let listingId: number;
  let initialIds: number[];

  test.beforeEach(async ({ api }) => {
    const seller = await api('seller');
    const mine = await seller.get('/api/v1/local/my-listings/');
    expect(mine.status()).toBe(200);
    const results: Listing[] = (await mine.json()).results;
    // 4.3a (B2): a photo in an active listing sends it to re-moderation, so the photo tests work on the
    // pending listing Toyota Camry (its status does not change from the photo), not on the shared active
    // Skoda.
    const listing = results.find((l) => l.make === 'Toyota' && l.model === 'Camry' && l.status === 'pending');
    expect(listing, 'e2e_seed: pending-оголошення Toyota Camry продавця').toBeTruthy();
    listingId = listing!.id;
    const detail = await seller.get(`/api/v1/local/listings/${listingId}/`);
    expect(detail.status()).toBe(200);
    initialIds = ((await detail.json()).images as Img[]).map((i) => i.id);
  });

  test.afterEach(async ({ api }) => {
    // We remove everything the test added: other specs see the listing with one photo from the seed.
    const seller = await api('seller');
    const detail = await seller.get(`/api/v1/local/listings/${listingId}/`);
    const images: Img[] = (await detail.json()).images;
    for (const img of images.filter((i) => !initialIds.includes(i.id))) {
      const res = await seller.delete(`/api/v1/local/listings/${listingId}/images/${img.id}/`);
      expect(res.status()).toBe(204);
    }
  });

  // 4.2: the counter with the limits hint — «Фото (1/15 · jpg/png/webp · до 8 МБ)».
  const counter = (n: number) => new RegExp(`^Фото \\(${n}/15 ·`);

  test('JPEG with GPS: the photo appears, the file has no EXIF, uuid name, nosniff', async ({ page }) => {
    const source = fs.readFileSync(GPS_PHOTO);
    expect(source.includes(EXIF_MARKER), 'фікстура має EXIF з GPS').toBe(true);

    await page.goto(`/local/${listingId}/edit`);
    await expect(page.getByText(counter(initialIds.length))).toBeVisible();

    const uploaded = page.waitForResponse(
      (r) => r.url().endsWith(`/listings/${listingId}/images/`) && r.request().method() === 'POST',
    );
    await page.locator('input[type="file"]').setInputFiles({
      name: 'my-home-gps.jpg', mimeType: 'image/jpeg', buffer: source,
    });
    const response = await uploaded;
    expect(response.status()).toBe(201);
    const [created] = (await response.json()) as Img[];

    await expect(page.getByText(counter(initialIds.length + 1))).toBeVisible();

    // The serializer may return a relative path /media/… — the base is the stand address.
    const url = new URL(created.image!, page.url());
    expect(url.pathname).toMatch(/^\/media\/local_listings\/[0-9a-f]{32}\.jpg$/);
    expect(url.pathname).not.toContain('my-home');

    const file = await page.request.get(url.pathname);
    expect(file.status()).toBe(200);
    expect(file.headers()['x-content-type-options']).toBe('nosniff');
    expect(file.headers()['content-type']).toBe('image/jpeg');
    expect((await file.body()).includes(EXIF_MARKER)).toBe(false);
  });

  test.describe('F4: photo deletion can be undone', () => {
    const isDelete = (r: { url(): string; method(): string }) => r.method() === 'DELETE' && r.url().includes('/images/');
    const undo = (page: Page) => page.getByRole('button', { name: 'Повернути' });
    const ids = async (api: (r: 'seller') => Promise<APIRequestContext>) => {
      const res = await (await api('seller')).get(`/api/v1/local/listings/${listingId}/`);
      return ((await res.json()).images as Img[]).map((i) => i.id);
    };

    /** Opens the edit page with one more photo than the seed has and deletes that photo. */
    async function openAndDelete(page: Page, api: (r: 'seller') => Promise<APIRequestContext>) {
      const res = await (await api('seller')).post(`/api/v1/local/listings/${listingId}/images/`, {
        multipart: { images: { name: 'a.jpg', mimeType: 'image/jpeg', buffer: fs.readFileSync(GPS_PHOTO) } },
      });
      expect(res.status()).toBe(201);
      const total = initialIds.length + 1;
      await page.goto(`/local/${listingId}/edit`);
      await expect(page.getByText(counter(total))).toBeVisible();
      await page.getByRole('button', { name: `Видалити фото ${total}` }).click();
      await expect(page.getByText(counter(total - 1))).toBeVisible();
      await expect(undo(page)).toBeFocused();
      return total;
    }

    test('«Повернути» — the photo is in place, there is no deletion request', async ({ page, api }) => {
      await page.clock.install();
      let deleted = 0;
      page.on('request', (r) => { if (isDelete(r)) deleted++; });
      const total = await openAndDelete(page, api);
      await undo(page).click();
      await expect(page.getByText(counter(total))).toBeVisible();
      await expect(undo(page)).toBeHidden();
      await page.clock.runFor(30_000);
      expect(deleted).toBe(0);
      expect(await ids(api)).toHaveLength(total);
    });

    test('without «Повернути» the photo is deleted after 10 seconds', async ({ page, api }) => {
      await page.clock.install();
      const total = await openAndDelete(page, api);
      const sent = page.waitForResponse((r) => isDelete(r.request()));
      await page.clock.runFor(11_000);
      expect((await sent).status()).toBe(204);
      await expect(undo(page)).toBeHidden();
      expect(await ids(api)).toHaveLength(total - 1);
    });

    test('a closed page confirms the deletion', async ({ page, api }) => {
      const total = await openAndDelete(page, api);
      await page.goto('/about');
      await expect.poll(async () => (await ids(api)).length).toBe(total - 1);
    });

    test('server refusal: the photo returns with a reason', async ({ page, api }) => {
      await page.clock.install();
      await page.route('**/images/*/', (route) => (isDelete(route.request())
        ? route.fulfill({ status: 400, json: { detail: 'Не можна видалити: причина.' } }) : route.continue()));
      const total = await openAndDelete(page, api);
      await page.clock.runFor(11_000);
      await expect(page.getByText('Не можна видалити: причина.')).toBeVisible();
      await expect(page.getByText(counter(total))).toBeVisible();
    });

    test('the last photo is not deleted: the reason at once, without a request', async ({ page }) => {
      expect(initialIds, 'сид: одне фото').toHaveLength(1);
      await page.goto(`/local/${listingId}/edit`);
      await page.getByRole('button', { name: 'Видалити фото 1' }).click();
      await expect(page.getByText('Не можна видалити: потрібно щонайменше 1 фото.')).toBeVisible();
      await expect(page.getByText(counter(1))).toBeVisible();
      await expect(undo(page)).toBeHidden();
    });
  });

  test('HTML disguised as .jpg and a file over the limit - an error, the photo is not added', async ({ page }) => {
    await page.goto(`/local/${listingId}/edit`);
    await expect(page.getByText(counter(initialIds.length))).toBeVisible();
    const input = page.locator('input[type="file"]');

    const rejectedHtml = page.waitForResponse(
      (r) => r.url().endsWith(`/listings/${listingId}/images/`) && r.request().method() === 'POST',
    );
    await input.setInputFiles({
      name: 'evil.jpg', mimeType: 'image/jpeg',
      buffer: Buffer.from('<html><body><script>alert(document.cookie)</script></body></html>'),
    });
    expect((await rejectedHtml).status()).toBe(400);
    await expect(page.getByText(/«evil\.jpg»: Файл не є зображенням/)).toBeVisible();

    // 4.2: a file over the limit is cut off by the form (limit from /local/config/), there is no request to the
    // server.
    // The server-side size check is covered by the backend tests core/uploads.
    const big = Buffer.concat([fs.readFileSync(GPS_PHOTO), Buffer.alloc(OVER_LIMIT_BYTES)]);
    await expectNoRequest(
      page,
      (r) => r.url().endsWith(`/listings/${listingId}/images/`) && r.method() === 'POST',
      () => input.setInputFiles({ name: 'huge.jpg', mimeType: 'image/jpeg', buffer: big }),
    );
    await expect(page.getByText(/«huge\.jpg»: файл більший за 8 МБ/)).toBeVisible();

    await expect(page.getByText(counter(initialIds.length))).toBeVisible();
  });
});

test.describe('Tracking photo: private serving', () => {
  test.fixme('2.8 → module frozen until 2.9/2.10/2.11/3.3: watcher gets the photo; anonymous 401; direct paths - 404 nginx', async ({ request, api }) => {
    // e2e_seed: the buyer's container (buyer - watcher) with an event that has photos.
    const buyer = await api('buyer');
    const list = await buyer.get('/api/v1/shipments/');
    expect(list.status()).toBe(200);
    const [shipment] = (await list.json()).results as { id: number }[];
    expect(shipment, 'e2e_seed: контейнер покупця').toBeTruthy();
    const detail = await buyer.get(`/api/v1/shipments/${shipment.id}/`);
    expect(detail.status()).toBe(200);
    const body = await detail.text();
    expect(body).not.toContain('/media/');
    const events = JSON.parse(body).events as { photo: string | null }[];
    const photoUrl = events.find((e) => e.photo)?.photo;
    expect(photoUrl, 'e2e_seed: подія з фото').toMatch(/^\/api\/v1\/shipments\/\d+\/events\/\d+\/photo\/$/);

    // Watcher: Django checks the rights, nginx serves the file via X-Accel-Redirect.
    const own = await buyer.get(photoUrl!);
    expect(own.status()).toBe(200);
    expect(own.headers()['content-type']).toBe('image/jpeg');
    expect(own.headers()['x-accel-redirect']).toBeUndefined();
    const disposition = own.headers()['content-disposition'] ?? '';
    const fileName = disposition.match(/filename="([0-9a-f]{32}\.jpg)"/)?.[1];
    expect(fileName, `ім'я файлу з Content-Disposition: ${disposition}`).toBeTruthy();
    expect((await own.body()).subarray(0, 2).toString('hex')).toBe('ffd8');

    const anon = await request.get(photoUrl!);
    expect(anon.status()).toBe(401);

    for (const direct of [`/media/tracking_photos/${fileName}`, `/protected-media/tracking_photos/${fileName}`]) {
      const res = await request.get(direct);
      expect(res.status(), direct).toBe(404);
      // The response comes from nginx itself, not from a 404 page of Next.
      expect(res.headers()['x-powered-by'], direct).toBeUndefined();
      expect(await res.text(), direct).toContain('<center>nginx</center>');
    }
  });
});
