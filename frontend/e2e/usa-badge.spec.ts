/**
 * E2E: «brought from the USA» (4.11). The seller submits a listing with the tick, a VIN and an auction link;
 * the moderation itself is covered by Django tests, so the public badge is checked on the owner's view.
 */
import { test, expect, storageStatePath } from './fixtures';
import { catalogIds } from './helpers/catalog';
import { LISTING_SPECS } from './helpers/listing-form';

const LINK = 'https://auction.example.com/lot/1';

test.describe('USA badge (4.11): seller', () => {
  test.use({ storageState: storageStatePath('seller') });

  async function payload(seller: import('@playwright/test').APIRequestContext, extra: Record<string, unknown>) {
    const cities = await (await seller.get('/api/v1/local/cities/?q=вінниц')).json();
    return {
      ...LISTING_SPECS, ...(await catalogIds(seller, 'Skoda', 'Fabia')), year: 2016, mileage_km: 1, price: '1000',
      currency: 'USD', fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan', condition: 'used',
      region: cities[0].region, city: cities[0].id, description: '[E2E] usa', contact_phone: '+380501112290',
      agreed_to_rules: true, legal_confirmed: true, ...extra,
    };
  }

  test('success: the badge and the auction link are on the listing page', async ({ page, api }) => {
    const seller = await api('seller');
    const vin = `E2E0000${String(Date.now()).slice(-10)}`;
    const resp = await seller.post('/api/v1/local/listings/', {
      data: await payload(seller, { import_origin: 'usa', vin, auction_history_url: LINK }),
    });
    expect(resp.status()).toBe(201);
    await page.goto(`/local/${(await resp.json()).id}`);
    await expect(page.getByTestId('origin-badge').first()).toContainText('зі слів продавця');
    const link = page.getByRole('link', { name: 'Історія торгів на аукціоні' });
    await expect(link).toHaveAttribute('href', LINK);
    await expect(link).toHaveAttribute('rel', /noopener noreferrer/);
  });

  test('bypass: no VIN and a javascript link are refused', async ({ page, api }) => {
    const seller = await api('seller');
    const noVin = await seller.post('/api/v1/local/listings/', { data: await payload(seller, { import_origin: 'usa' }) });
    expect(noVin.status()).toBe(400);
    expect(Object.keys(await noVin.json())).toContain('vin');
    const badLink = await seller.post('/api/v1/local/listings/', {
      data: await payload(seller, { auction_history_url: 'javascript:alert(1)' }),
    });
    expect(badLink.status()).toBe(400);
    expect(Object.keys(await badLink.json())).toContain('auction_history_url');
    await page.goto('/local/new');
    const origin = page.getByLabel('Звідки пригнано авто');
    const lot = page.getByLabel("Посилання на лот аукціону (необов'язково)");
    await expect(lot).toHaveCount(0);
    await origin.selectOption({ label: 'США' });
    await expect(page.getByLabel('VIN-код авто *')).toHaveAttribute('required', '');
    await expect(lot).toBeVisible();
    await origin.selectOption({ label: 'Європа' });
    await expect(page.getByLabel('VIN-код авто', { exact: true })).not.toHaveAttribute('required');
  });
});
