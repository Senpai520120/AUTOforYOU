/**
 * E2E: the Next image optimizer accepts only allowed hosts (task 7.2, 08-C8, 08-S10).
 *
 * Allowed: backend media (host of NEXT_PUBLIC_API_URL, path /media/) and hosts from NEXT_PUBLIC_IMAGE_HOSTS.
 * Wide patterns (*.cloudfront.net, *.amazonaws.com) and auction hosts are not allowed by default.
 */
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] } });

const optimizer = (url: string) => `/_next/image?url=${encodeURIComponent(url)}&w=640&q=75`;

test.describe('next/image: host allowlist', () => {
  test('success: listing photo from backend media is served via /_next/image', async ({ request }) => {
    // In the e2e stack media is on http://localhost, and Next 16 forbids the optimizer local IPs
    // ("url" parameter is not allowed) regardless of the allowlist. Check on a stand with a domain/R2.
    test.fixme(true, '7.2-image-ok → 7.5 (стенд з доменом або R2)');
    const resp = await request.get('/api/v1/local/listings/');
    expect(resp.status()).toBe(200);
    const body = (await resp.json()) as { results: { images: { image: string | null }[] }[] };
    const image = body.results.flatMap((l) => l.images).find((i) => i.image)?.image;
    expect(image, 'e2e_seed створює оголошення з фото').toBeTruthy();
    const img = await request.get(optimizer(image!));
    expect(img.status()).toBe(200);
    expect(img.headers()['content-type']).toMatch(/^image\//);
  });

  test('bypass: arbitrary host, *.cloudfront.net, *.copart.com and amazonaws → 400', async ({ request }) => {
    for (const url of [
      'https://evil.example.com/x.jpg',
      'https://d1234.cloudfront.net/x.jpg',
      'https://cs.copart.com/v1/x.jpg',
      'https://bucket.s3.eu-central-1.amazonaws.com/x.jpg',
    ]) {
      const resp = await request.get(optimizer(url));
      expect(resp.status(), url).toBe(400);
    }
  });
});
