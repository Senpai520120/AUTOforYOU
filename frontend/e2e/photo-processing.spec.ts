/**
 * E2E: listing photo processing (task 8.4).
 * E2E stack: C2C_ENABLED=true, submission open, LOCAL_LISTING_MIN_PHOTOS=1 (default),
 * sizes - from the default settings. Data - e2e_seed: pending «[E2E] Toyota Camry (pending)» of the seller
 * with 1 photo (active is not touched: photos in active → pending).
 * The "Approve" action in admin without photos is checked by the Django test
 * (local_listings/tests_photos.py).
 */
import fs from 'fs';
import path from 'path';
import type { APIRequestContext } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { fillContactPhone, LISTING_SPECS, fillSpecs } from './helpers/listing-form';
import { catalogIds } from './helpers/catalog';

const LARGE = path.join(__dirname, 'fixtures', 'large-dimensions.jpg');

type Img = { id: number; image: string | null; thumbnail: string | null };

async function seeded(api: (r: 'seller') => Promise<APIRequestContext>) {
  const seller = await api('seller');
  const body = await (await seller.get('/api/v1/local/my-listings/')).json();
  const items: { id: number; description: string }[] = Array.isArray(body) ? body : body.results;
  const found = items.find((l) => l.description.startsWith('[E2E] Toyota Camry (pending)'));
  if (!found) throw new Error('e2e_seed: немає pending-оголошення'); // 4.3a (B2): photos of an active listing go to moderation
  return { seller, id: found.id };
}

test.describe('Photos: resize and thumbnails (8.4)', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('success: a large JPEG is reduced, the thumbnail is smaller than the original', async ({ page, api }) => {
    const { seller, id } = await seeded(api);
    const config = await (await seller.get('/api/v1/local/config/')).json();
    const resp = await seller.post(`/api/v1/local/listings/${id}/images/`, {
      multipart: { images: { name: 'big.jpg', mimeType: 'image/jpeg', buffer: fs.readFileSync(LARGE) } },
    });
    expect(resp.status()).toBe(201);
    const [img] = (await resp.json()) as Img[];
    try {
      expect(img.thumbnail).toMatch(/\/media\/local_listings\/thumbs\/[0-9a-f]{32}\.jpg$/);
      await page.goto('/ua'); // relative paths /media/… - from the stand address
      const sizes = await page.evaluate(async ([full, thumb]) => {
        const load = (src: string) => new Promise<[number, number]>((ok, fail) => {
          const el = new Image();
          el.onload = () => ok([el.naturalWidth, el.naturalHeight]);
          el.onerror = fail;
          el.src = src;
        });
        return { full: await load(full), thumb: await load(thumb) };
      }, [new URL(img.image!, 'http://localhost').pathname, new URL(img.thumbnail!, 'http://localhost').pathname]);
      expect(Math.max(...sizes.full)).toBeLessThan(3000); // original 3000×2000 reduced
      expect(Math.max(...sizes.thumb)).toBeLessThan(Math.max(...sizes.full));
      expect(config.min_photos).toBe(1);
    } finally {
      expect((await seller.delete(`/api/v1/local/listings/${id}/images/${img.id}/`)).status()).toBe(204);
    }
  });

  test('bypass: deleting the last photo via API → 400 with a reason', async ({ api }) => {
    const { seller, id } = await seeded(api);
    const detail = await (await seller.get(`/api/v1/local/my-listings/${id}/`)).json();
    expect(detail.photos_count).toBe(1);
    const resp = await seller.delete(`/api/v1/local/listings/${id}/images/${detail.images[0].id}/`);
    expect(resp.status()).toBe(400);
    expect((await resp.json()).detail).toBe('Не можна видалити: потрібно щонайменше 1 фото.');
  });

  test('bypass: a new listing without photos — «Додайте щонайменше 1 фото», no create request is sent', async ({ page }) => {
    await page.goto('/local/new');
    await page.getByLabel('Марка').fill('Skoda');
    await page.getByLabel('Модель').fill('Fabia');
    await page.getByLabel('Рік').fill('2016');
    await page.getByLabel('Пробіг, км').fill('150000');
    await fillSpecs(page);
    await page.getByLabel('Ціна').fill('7000');
    await page.getByRole('combobox', { name: 'Населений пункт *' }).fill('Вінниц');
    await page.getByRole('option', { name: /^Вінниця/ }).click();
    await page.getByLabel('Опис').fill('[E2E] без фото');
    await fillContactPhone(page, '+380501112297');
    // 8.5: two marks - the rules and «not in the wanted list, not pledged»
    await page.getByRole('checkbox', { name: /правилами/ }).check();
    await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
    await expectNoRequest(
      page, (r) => r.url().endsWith('/api/v1/local/listings/') && r.method() === 'POST',
      async () => { await page.getByRole('button', { name: 'Надіслати на модерацію' }).click(); },
    );
    await expect(page.getByText('Додайте щонайменше 1 фото').first()).toBeVisible();
  });

  test('account: a yellow badge «Додайте щонайменше 1 фото» on a listing without photos', async ({ page, api }) => {
    const { seller } = await seeded(api);
    const cities = await (await seller.get('/api/v1/local/cities/?q=вінниц')).json();
    const created = await seller.post('/api/v1/local/listings/', {
      data: {
        ...LISTING_SPECS, ...(await catalogIds(seller, 'Skoda', 'Fabia')), year: 2014, mileage_km: 1, price: '1000', currency: 'USD',
        fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan', condition: 'used',
        region: cities[0].region, city: cities[0].id, description: '[E2E] плашка', contact_phone: '+380501112296',
        agreed_to_rules: true, legal_confirmed: true,
      },
    });
    expect(created.status()).toBe(201);
    const listingId = (await created.json()).id;
    await page.goto('/me/local-listings');
    const card = page.locator('li, article, div').filter({ hasText: 'Skoda Fabia 2014' }).filter({
      has: page.getByRole('status').filter({ hasText: 'Додайте щонайменше 1 фото' }),
    }).last();
    await expect(card).toBeVisible();
    await expect(card.getByRole('link', { name: 'Додати фото' })).toHaveAttribute('href', `/local/${listingId}/edit`);
  });
});
