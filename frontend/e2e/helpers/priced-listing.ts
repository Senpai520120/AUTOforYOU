import fs from 'node:fs';
import path from 'node:path';
import type { APIRequestContext, Browser } from '@playwright/test';
import { expect } from '../fixtures';
import { catalogIds } from './catalog';
import { LISTING_SPECS } from './listing-form';
import { approveInAdmin } from './moderation';

const PHOTO = path.join(__dirname, '..', 'fixtures', 'car-1.jpg');

export async function reprice(seller: APIRequestContext, id: number, price: string) {
  expect((await seller.patch(`/api/v1/local/listings/${id}/`, { data: { price } })).status()).toBe(200);
}

/** A moderator cannot approve an ad without a photo. */
export async function addPhoto(seller: APIRequestContext, id: number) {
  const photo = await seller.post(`/api/v1/local/listings/${id}/images/`, {
    multipart: { images: { name: 'car.jpg', mimeType: 'image/jpeg', buffer: fs.readFileSync(PHOTO) } },
  });
  expect(photo.status()).toBe(201);
}

/** A USD ad created through the API with one photo, approved after each price: only approved prices are public. */
export async function publishedWithPrices(
  browser: Browser, seller: APIRequestContext, prices: string[], note = 'price history',
): Promise<number> {
  const [city] = await (await seller.get('/api/v1/local/cities/?q=вінниц')).json();
  const created = await seller.post('/api/v1/local/listings/', {
    data: {
      ...LISTING_SPECS, ...(await catalogIds(seller, 'Skoda', 'Fabia')), year: 2015, mileage_km: 1, price: prices[0],
      currency: 'USD', fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan', condition: 'used',
      region: city.region, city: city.id, description: `[E2E] ${note} ${Date.now() % 100000}`,
      contact_phone: '+380501112296', agreed_to_rules: true, legal_confirmed: true,
    },
  });
  expect(created.status()).toBe(201);
  const { id } = await created.json();
  await addPhoto(seller, id);
  await approveInAdmin(browser, id);
  for (const price of prices.slice(1)) {
    await reprice(seller, id, price);
    await approveInAdmin(browser, id);
  }
  return id;
}
