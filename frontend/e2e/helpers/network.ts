import { expect, type Page, type Request } from '@playwright/test';

/**
 * Checks that during `action()` and for another `ms` ms after it there was NO request that matches `match`.
 *
 * The subscription to `page.on('request')` is made BEFORE action(), so the request cannot be missed.
 * An instant check of "no result" gives a false green: the response arrives asynchronously, so a waiting
 * window is needed.
 */
export async function expectNoRequest(
  page: Page,
  match: (r: Request) => boolean,
  action: () => Promise<void>,
  ms = 2000,
): Promise<void> {
  const hits: string[] = [];
  const listener = (r: Request) => {
    if (match(r)) hits.push(`${r.method()} ${r.url()}`);
  };
  page.on('request', listener);
  try {
    await action();
    // The only permitted place for waitForTimeout: here we wait exactly for the ABSENCE of an event,
    // so there is no condition that could be waited for via expect/waitFor.
    await page.waitForTimeout(ms);
  } finally {
    page.off('request', listener);
  }
  expect(hits, `Очікували відсутність запиту, але був(ли): ${hits.join(', ')}`).toHaveLength(0);
}
