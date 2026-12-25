/**
 * E2E: 9.1 fields of a private ad. VIN and plate stay hidden from a guest; the seller's second ad with a VIN is
 * refused; the power and exchange filters work. Privacy of the other outputs is covered by Django tests.
 */
import { test, expect, answerCookieBanner, storageStatePath } from './fixtures';
import { catalogIds } from './helpers/catalog';
import { LISTING_SPECS, openMobileFilters } from './helpers/listing-form';
import { approveInAdmin } from './helpers/moderation';
import { addPhoto } from './helpers/priced-listing';

const PLATE = 'AA1234BB';

test.describe('Ad growth fields (9.1)', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('a guest sees neither the hidden VIN nor the plate; one ad of a seller per VIN', async ({ browser, page, api }) => {
    test.slow(); // a moderator login
    const seller = await api('seller');
    const cities = await (await seller.get('/api/v1/local/cities/?q=вінниц')).json();
    const vin = `E2E9100${String(Date.now()).slice(-10)}`;
    const data = {
      ...LISTING_SPECS, ...(await catalogIds(seller, 'Skoda', 'Fabia')), year: 2016, mileage_km: 1, price: '1000',
      currency: 'USD', fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan', condition: 'used',
      region: cities[0].region, city: cities[0].id, description: '[E2E] growth fields',
      contact_phone: '+380501112290', agreed_to_rules: true, legal_confirmed: true,
      vin, plate_number: PLATE, engine_power_hp: 150,
    };
    const created = await seller.post('/api/v1/local/listings/', { data });
    expect(created.status()).toBe(201);
    const { id } = await created.json();

    const again = await seller.post('/api/v1/local/listings/', { data });
    expect(again.status()).toBe(400);
    expect(Object.keys(await again.json())).toEqual(['vin']);

    await page.goto(`/local/${id}`);
    await expect(page.getByText(`Держномер: ${PLATE} (покупці не бачать)`)).toBeVisible();
    await expect(page.getByText('150 к.с. (110 кВт)')).toBeVisible();

    await addPhoto(seller, id);
    await approveInAdmin(browser, id);
    const context = await browser.newContext({
      baseURL: test.info().project.use.baseURL, storageState: { cookies: [], origins: [] },
    });
    await answerCookieBanner(context);
    const guest = await context.newPage();
    await guest.goto(`/local/${id}`);
    await expect(guest.getByText('150 к.с. (110 кВт)')).toBeVisible();
    // the whole document, the data Next sends to the browser included
    const html = await guest.content();
    const answer = await (await guest.request.get(`/api/v1/local/listings/${id}/`)).text();
    for (const secret of [vin, vin.slice(-6), PLATE]) {
      expect(html).not.toContain(secret);
      expect(answer).not.toContain(secret);
    }
    await context.close();
    // the ad is active now: take it down, so it does not stay in the catalog of the other specs
    expect((await seller.delete(`/api/v1/local/listings/${id}/`)).status()).toBe(204);
  });

  test('power and exchange filters are kept in the address and reset', { tag: '@mobile' }, async ({ page, isMobile }) => {
    await page.goto('/ua');
    if (isMobile) await openMobileFilters(page);
    await page.getByRole('button', { name: /^Більше фільтрів/ }).click();
    await page.getByLabel('Потужність від, к.с.').fill('100');
    await page.getByLabel('Обмін').selectOption('true');
    // a desktop applies the filters as they change; a phone closes the panel with the button
    if (isMobile) await page.getByRole('button', { name: /^Показати/ }).click();
    await expect(page).toHaveURL(/engine_power_min=100/);
    await expect(page).toHaveURL(/exchange=true/);
    if (isMobile) await openMobileFilters(page);
    await page.getByRole('button', { name: 'Скинути фільтри' }).click();
    await expect(page).toHaveURL(/\/ua$/);
  });
});
