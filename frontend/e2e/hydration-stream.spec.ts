/**
 * E2E: a Suspense boundary that streams late must hydrate, not be re-rendered on the client.
 *
 * React outlines a large boundary (the /register form) into a late `<div hidden id="S:0">` segment
 * and reveals it from a queue. Under CI load the segment arrived after hydration; the auth state then
 * changed the AuthProvider context value, React re-rendered the still-dehydrated form on the client,
 * and the queued server copy was revealed as well: two email inputs, one hidden (strict-mode errors in
 * attribution, register, c2c-submit-ux and seo).
 *
 * The test reproduces the slow stream: a local proxy holds the segment back for ~2 s, the window
 * where React delays the reveal, while the document stays open as a real stream does.
 */
import http from 'node:http';
import type { AddressInfo } from 'node:net';
import { test, expect } from './fixtures';

// The proxy origin differs from the site's, so the page CSP would block its own requests.
test.use({ bypassCSP: true });

const HOLD_MS = 2000;
const SEGMENT_START = '<div hidden id="S:';

function startSlowProxy(target: URL): Promise<http.Server> {
  const server = http.createServer((req, res) => {
    const upstream = http.request({
      host: target.hostname, port: target.port || 80, path: req.url, method: req.method,
      headers: { ...req.headers, host: target.host, 'accept-encoding': 'identity' },
    }, (up) => {
      if (!(up.headers['content-type'] ?? '').includes('text/html')) {
        res.writeHead(up.statusCode ?? 502, up.headers);
        up.pipe(res);
        return;
      }
      const chunks: Buffer[] = [];
      up.on('data', (c: Buffer) => chunks.push(c));
      up.on('end', () => {
        const html = Buffer.concat(chunks).toString('utf8');
        const headers = { ...up.headers };
        delete headers['content-length'];
        res.writeHead(up.statusCode ?? 502, headers);
        const cut = html.indexOf(SEGMENT_START);
        if (cut < 0) { res.end(html); return; }
        res.write(html.slice(0, cut));
        setTimeout(() => res.end(html.slice(cut)), HOLD_MS);
      });
    });
    req.pipe(upstream);
  });
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve(server)));
}

test('/register: the late-streamed form hydrates the server HTML, no client copy', async ({ page, baseURL }) => {
  const server = await startSlowProxy(new URL(baseURL!));
  try {
    // Remember the email input that arrives in the server segment, before React can touch it.
    await page.addInitScript(() => {
      new MutationObserver((records, observer) => {
        for (const r of records) for (const n of r.addedNodes) {
          if (n instanceof HTMLElement && n.matches('div[hidden][id^="S:"]')) {
            (window as unknown as { __ssrEmail?: Element | null }).__ssrEmail = n.querySelector('input[type="email"]');
            observer.disconnect();
          }
        }
      }).observe(document, { childList: true, subtree: true });
    });
    const { port } = server.address() as AddressInfo;
    await page.goto(`http://127.0.0.1:${port}/register`);

    const segmentArrived = () => page.evaluate(() => !!(window as unknown as { __ssrEmail?: Element }).__ssrEmail);
    await expect.poll(segmentArrived, { message: 'no late segment: the form is not outlined any more' }).toBe(true);
    const email = page.locator('input[type="email"]');
    await expect(email).toBeVisible();
    await expect(email).toHaveCount(1);
    const hydrated = await page.evaluate(() =>
      document.querySelector('input[type="email"]') === (window as unknown as { __ssrEmail?: Element }).__ssrEmail);
    expect(hydrated, 'the form was re-rendered on the client instead of hydrated').toBe(true);
  } finally {
    server.close();
  }
});
