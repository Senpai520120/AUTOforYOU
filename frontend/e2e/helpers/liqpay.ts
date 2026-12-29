/**
 * LiqPay without LiqPay: an intercepted checkout and callback, signed with the test key of the e2e stack
 * (scripts/e2e-run.sh takes it from .env.e2e). Nothing goes outside.
 */
import { createHash } from 'node:crypto';
import type { Locator, Page } from '@playwright/test';

export const LIQPAY_PRIVATE_KEY = process.env.E2E_LIQPAY_PRIVATE_KEY ?? '';
const PUBLIC_KEY = process.env.E2E_LIQPAY_PUBLIC_KEY ?? 'e2e_sandbox_public_not_a_secret';

/** LiqPay signature: base64(sha1(private + data + private)); data = base64(JSON). */
export function signedCallback(fields: Record<string, unknown>) {
  const data = Buffer.from(JSON.stringify({ version: 3, public_key: PUBLIC_KEY, action: 'pay', payment_id: 424242, ...fields })).toString('base64');
  const signature = createHash('sha1').update(LIQPAY_PRIVATE_KEY + data + LIQPAY_PRIVATE_KEY).digest('base64');
  return { data, signature };
}

export type Checkout = { orderId: string; amount: string; currency: string; serverUrl: string; resultUrl: string };

/** «Оплатити» in the open tariff modal; liqpay.com is intercepted, data is read from the URL. */
export async function payInDialog(page: Page, dialog: Locator, tariffName: string): Promise<Checkout> {
  await page.route('https://www.liqpay.com/**', (route) =>
    route.fulfill({ contentType: 'text/html', body: '<html><body>LiqPay stub</body></html>' }),
  );
  await dialog.getByLabel(new RegExp(tariffName)).check();
  const checkoutReq = page.waitForRequest((r) => r.url().startsWith('https://www.liqpay.com/api/3/checkout'));
  await dialog.getByRole('button', { name: /Оплатити/ }).click();
  const url = new URL((await checkoutReq).url());
  // Let the redirect to the LiqPay stub finish, otherwise a following page.goto is interrupted by it.
  await page.waitForURL(/^https:\/\/www\.liqpay\.com\//);
  const d = JSON.parse(Buffer.from(url.searchParams.get('data') ?? '', 'base64').toString());
  return { orderId: d.order_id, amount: String(d.amount), currency: d.currency, serverUrl: d.server_url, resultUrl: d.result_url };
}

export const pathOf = (u: string) => { const x = new URL(u); return x.pathname + x.search; };
