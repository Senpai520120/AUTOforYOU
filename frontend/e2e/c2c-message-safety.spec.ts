/**
 * E2E: warnings on suspicious messages and the advice next to a revealed phone (task 9.6).
 * The e2e stack runs with C2C_ENABLED=true; e2e_seed gives an active ad of the seller.
 * What counts as suspicious is covered by messaging/tests_safety.py.
 */
import type { APIRequestContext } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

async function sellerActiveListingId(seller: APIRequestContext): Promise<number> {
  const body = await (await seller.get('/api/v1/local/my-listings/')).json();
  const items: { id: number; description: string }[] = Array.isArray(body) ? body : body.results;
  const found = items.find((l) => l.description.startsWith('[E2E] Skoda Octavia'));
  if (!found) throw new Error('e2e_seed: no active listing of the seller');
  return found.id;
}

test.describe('Message safety (9.6)', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('success: there is a tip under the phone', async ({ page, api }) => {
    await page.goto(`/local/${await sellerActiveListingId(await api('seller'))}`);
    await expect(page.getByTestId('phone-safety-note')).toHaveCount(0);
    await page.getByRole('button', { name: 'Показати телефон' }).click();
    await expect(page.getByTestId('phone-safety-note')).toContainText('Не переказуйте гроші');
  });

  test('bypass: seller asks for prepayment via a link with markup — the reader is warned, HTML is not executed', async ({ page, api }) => {
    const seller = await api('seller');
    const buyer = await api('buyer');
    const started = await buyer.post('/api/v1/messages/start/', {
      data: { listing_type: 'local', listing_id: await sellerActiveListingId(seller), text: '[E2E] Чи актуально?' },
    });
    expect(started.ok()).toBeTruthy();
    const { conversation_id: conversation } = await started.json();
    const text = `[E2E] Скиньте передоплату ${Date.now() % 100000} і код із SMS: <img src=x> pay-check.top/go`;
    expect((await seller.post(`/api/v1/messages/conversations/${conversation}/`, { data: { text } })).status()).toBe(201);

    await page.goto(`/me/messages?conv=${conversation}`);
    const message = page.getByRole('log').locator('p', { hasText: text });
    await expect(message).toHaveText(text);
    await expect(message.locator('img, a')).toHaveCount(0);
    const warning = message.locator('..').getByTestId('message-warning');
    await expect(warning).toContainText('йдеться про передоплату');
    await expect(warning).toContainText('не повідомляйте CVV і код із SMS', { ignoreCase: true });
    await expect(warning).toContainText('Стороннє посилання');
  });
});
