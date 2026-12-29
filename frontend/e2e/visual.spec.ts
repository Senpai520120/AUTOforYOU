/**
 * 11.15-VIS: visual tests of key pages (toHaveScreenshot).
 *
 * Baseline snapshots are NOT in the repository: fonts and rendering on Windows and Linux differ, so they must
 * be taken
 * only in the CI environment (Linux), otherwise CI will be red. While there are no snapshots,
 * the tests are marked as test.fixme. How to take the baseline (from frontend/, the e2e stack is started per
 * the CLAUDE.md rules):
 *   1) remove `.fixme` below (replace with `test`);
 *   2) npx playwright test visual.spec.ts --project=chromium --update-snapshots
 *      (in a Linux container, e.g. mcr.microsoft.com/playwright, or in CI);
 *   3) commit e2e/visual.spec.ts-snapshots/*-chromium-linux.png.
 * Then `npx playwright test visual.spec.ts --project=chromium` compares with the baseline.
 *
 * maxDiffPixelRatio 0.02: allows up to 2% of differing pixels: small text smoothing between runs; a layout or
 * color shift
 * of a button clearly exceeds this threshold. Dynamic parts (rates, dates, the catalog grid of listings) are
 * masked.
 */
import { test, expect } from './fixtures';

const SHOT = { maxDiffPixelRatio: 0.02, animations: 'disabled' as const, fullPage: true };

const PAGES = [
  { name: 'home', path: '/' },
  { name: 'calculator', path: '/calculator' },
  { name: 'catalog-ua', path: '/ua' },
];

test.describe('11.15-VIS visual snapshots', () => {
  test.skip(({ browserName }) => browserName !== 'chromium', 'знімки лише Chromium');

  for (const p of PAGES) {
    test.fixme(`11.15-VIS → снять базовые снимки в CI (Linux) командой --update-snapshots: ${p.name}`, async ({ page }) => {
      await page.goto(p.path);
      await page.waitForLoadState('networkidle');
      // Dynamic blocks: listing cards, dates/rates (elements with data-dynamic), cookie banner.
      const masks = [
        page.locator('article'),
        page.locator('[data-dynamic]'),
        page.locator('time'),
        page.getByRole('dialog'),
      ];
      await expect(page).toHaveScreenshot(`${p.name}.png`, { ...SHOT, mask: masks });
    });
  }
});
