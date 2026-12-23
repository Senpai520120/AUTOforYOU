/**
 * E2E: the seller orders and turns the photos of an ad (task 9.2). The spec makes its own ad and deletes it.
 */
import fs from 'fs';
import path from 'path';
import { test, expect, storageStatePath } from './fixtures';
import { LISTING_SPECS } from './helpers/listing-form';
import { catalogIds } from './helpers/catalog';
import { approveInAdmin } from './helpers/moderation';

const PHOTO = path.join(__dirname, 'fixtures', 'large-dimensions.jpg'); // 3:2, a turn swaps the sides
const PHONE = { width: 375, height: 800 };
const WARNING = /поверне оголошення на модерацію/;

type Img = { id: number; image: string; is_primary: boolean };

test.describe('Фото: порядок і поворот (9.2) @mobile', () => {
  test.use({ storageState: storageStatePath('seller'), viewport: PHONE });

  test('перемістити з клавіатури та обернути: порядок і файл зберігаються', async ({ page, api, browser }) => {
    const seller = await api('seller');
    const cities = await (await seller.get('/api/v1/local/cities/?q=вінниц')).json();
    const created = await seller.post('/api/v1/local/listings/', {
      data: {
        ...LISTING_SPECS, ...(await catalogIds(seller, 'Skoda', 'Fabia')), year: 2013, mileage_km: 1, price: '1000',
        currency: 'USD', fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan', condition: 'used',
        region: cities[0].region, city: cities[0].id, description: '[E2E] порядок фото', contact_phone: '+380501112296',
        agreed_to_rules: true, legal_confirmed: true,
      },
    });
    expect(created.status()).toBe(201);
    const id = (await created.json()).id;
    const stored = async (): Promise<Img[]> =>
      (await (await seller.get(`/api/v1/local/my-listings/${id}/`)).json()).images;
    try {
      const file = { name: 'p.jpg', mimeType: 'image/jpeg', buffer: fs.readFileSync(PHOTO) };
      for (let i = 0; i < 2; i += 1) {
        const resp = await seller.post(`/api/v1/local/listings/${id}/images/`, { multipart: { images: file } });
        expect(resp.status()).toBe(201);
      }
      const [first, second] = await stored();

      await page.goto(`/local/${id}/edit`);
      await expect(page.getByRole('button', { name: 'Перемістити фото 1 пізніше' })).toBeVisible();
      await expect(page.getByText(WARNING)).toHaveCount(0); // not approved yet: nothing to lose

      await approveInAdmin(browser, id);
      await page.reload();
      await expect(page.getByText(WARNING)).toBeVisible();
      for (const name of ['Перемістити фото 1 пізніше', 'Обернути фото 1 на 90°']) {
        await expect(page.getByRole('button', { name })).toHaveAccessibleDescription(WARNING);
      }
      await page.getByRole('button', { name: 'Перемістити фото 1 пізніше' }).press('Enter');
      await expect(page.getByText('Фото переміщено на місце 2 з 2.')).toBeAttached();
      await expect(page.getByRole('button', { name: 'Перемістити фото 2 пізніше' })).toBeFocused();
      await expect.poll(async () => (await stored()).map((i) => [i.id, i.is_primary]))
        .toEqual([[second.id, true], [first.id, false]]);

      await page.getByRole('button', { name: 'Обернути фото 2 на 90°' }).click();
      await expect(page.getByText('Фото 2 обернуто на 90°.')).toBeAttached();
      expect((await stored())[1].image).not.toBe(first.image);
      const turned = page.getByRole('img', { name: 'Фото 2 з 2' });
      await expect.poll(() => turned.evaluate((el: HTMLImageElement) => el.naturalHeight > el.naturalWidth)).toBe(true);

      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow).toBeLessThanOrEqual(0);
    } finally {
      expect((await seller.delete(`/api/v1/local/listings/${id}/`)).status()).toBe(204);
    }
  });
});
