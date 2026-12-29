/**
 * E2E: consent log (1.14) — "Cookie settings" in the footer, JSON choice with version,
 * compatibility with the old value, repeated consent by version, 18+ bypass.
 */
import { test, expect } from './fixtures';
import type { Page } from '@playwright/test';
import { expectNoRequest } from './helpers/network';
import { captchaToken } from './helpers/captcha';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import ts from 'typescript';

test.use({ cookieBanner: true, storageState: { cookies: [], origins: [] } });

const BANNER = 'Налаштування файлів cookie';
const SETTINGS_URL = '**/api/v1/site-settings/';

// The banner reads public settings from the browser, so they can be replaced via page.route.
const mockSettings = (page: Page, version: string, reconsent: boolean) =>
  page.route(SETTINGS_URL, async (route) => {
    const resp = await route.fetch();
    const body = await resp.json();
    await route.fulfill({
      response: resp,
      json: { ...body, legal_docs_version: version, legal_docs_reconsent_required: reconsent },
    });
  });

const rawConsent = (page: Page) => page.evaluate(() => localStorage.getItem('cookie_consent'));

// The function is serialized into the browser, so there are no closures: data is passed as an argument.
const seedConsent = (page: Page, level: string, version: string) =>
  page.addInitScript(
    (v) => localStorage.setItem('cookie_consent', JSON.stringify({ ...v, ts: '2026-01-01T00:00:00Z' })),
    { level, version },
  );

test.describe('Cookie settings in the footer (1.14)', () => {
  for (const path of ['/', '/calculator', '/privacy']) {
    test(`кнопка у футері ${path}: відкриває панель, вибір зберігається як JSON з version`, async ({ page }) => {
      await mockSettings(page, '2026-10-01', false);
      await page.addInitScript(() => localStorage.setItem('cookie_consent', 'all'));
      await page.goto(path);
      const footerBtn = page.getByRole('contentinfo').getByRole('button', { name: 'Налаштування cookie' });
      await expect(footerBtn).toBeVisible();
      const banner = page.getByRole('dialog', { name: BANNER });
      await expect(banner).toHaveCount(0);
      await footerBtn.click();
      await expect(banner).toBeVisible();
      await expect(banner.getByTestId('cookie-current-choice')).toContainText('Прийняті всі');
      await banner.getByRole('button', { name: 'Лише необхідні' }).click();
      await expect(banner).toBeHidden();
      const value = JSON.parse((await rawConsent(page))!);
      expect(value.level).toBe('necessary');
      expect(value.version).toBe('2026-10-01');
      expect(typeof value.ts).toBe('string');
    });
  }

  test('the panel closes without changing the choice', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('cookie_consent', 'necessary'));
    await page.goto('/');
    await page.getByRole('contentinfo').getByRole('button', { name: 'Налаштування cookie' }).click();
    const banner = page.getByRole('dialog', { name: BANNER });
    await banner.getByRole('button', { name: 'Закрити' }).click();
    await expect(banner).toBeHidden();
    expect(await rawConsent(page)).toBe('necessary');
  });
});

test.describe('Compatibility and repeated consent (1.14)', () => {
  test('old value "all": banner does not appear, the choice is not lost', async ({ page }) => {
    await mockSettings(page, '2026-10-01', false);
    await page.addInitScript(() => localStorage.setItem('cookie_consent', 'all'));
    const settingsLoaded = page.waitForResponse(SETTINGS_URL);
    await page.goto('/cookies');
    await settingsLoaded;
    await expect(page.locator('strong', { hasText: 'Прийняті всі' })).toBeVisible();
    await expect(page.getByRole('dialog', { name: BANNER })).toHaveCount(0);
    expect(await rawConsent(page)).toBe('all');
  });

  test('new version + reconsent_required=true: banner appears again', async ({ page }) => {
    await mockSettings(page, 'v2', true);
    await seedConsent(page, 'all', 'v1');
    await page.goto('/');
    await expect(page.getByRole('dialog', { name: BANNER })).toBeVisible();
  });

  test('new version + reconsent_required=false: choice remains', async ({ page }) => {
    await mockSettings(page, 'v2', false);
    await seedConsent(page, 'all', 'v1');
    const settingsLoaded = page.waitForResponse(SETTINGS_URL);
    await page.goto('/cookies');
    await settingsLoaded;
    await expect(page.locator('strong', { hasText: 'Прийняті всі' })).toBeVisible();
    await expect(page.getByRole('dialog', { name: BANNER })).toHaveCount(0);
  });

  test('same version + reconsent_required=true: no banner', async ({ page }) => {
    await mockSettings(page, 'v1', true);
    await seedConsent(page, 'necessary', 'v1');
    const settingsLoaded = page.waitForResponse(SETTINGS_URL);
    await page.goto('/cookies');
    await settingsLoaded;
    await expect(page.locator('strong', { hasText: 'Лише необхідні' })).toBeVisible();
    await expect(page.getByRole('dialog', { name: BANNER })).toHaveCount(0);
  });

  test('corrupted JSON: page works, banner as on the first visit', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('cookie_consent', '{broken'));
    await page.goto('/');
    await expect(page.getByRole('dialog', { name: BANNER })).toBeVisible();
    await expect(page.getByRole('contentinfo')).toBeVisible();
  });

  test('settings API unavailable (500): banner works without version', async ({ page }) => {
    await page.route(SETTINGS_URL, (route) => route.fulfill({ status: 500, body: 'err' }));
    await page.goto('/');
    const banner = page.getByRole('dialog', { name: BANNER });
    await expect(banner).toBeVisible();
    await banner.getByRole('button', { name: 'Лише необхідні' }).click();
    await expect(banner).toBeHidden();
    const value = JSON.parse((await rawConsent(page))!);
    expect(value.level).toBe('necessary');
    expect(value.version).toBeNull();
  });
});

test.describe('18+ bypass (1.14)', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('cookie_consent', 'necessary'));
  });

  test('registration form without 18+ is not submitted', async ({ page, uniqueEmail }) => {
    await page.goto('/register');
    await page.fill('input[type="email"]', uniqueEmail);
    await page.locator('input[type="password"]').first().fill('StrongPass123!');
    await page.locator('input[type="password"]').nth(1).fill('StrongPass123!');
    await page.getByLabel(/Погоджуюсь з/).check();
    const isRegisterPost = (r: { url(): string; method(): string }) =>
      r.url().includes('/auth/register/') && r.method() === 'POST';
    await expectNoRequest(page, isRegisterPost, async () => {
      await page.getByRole('button', { name: 'Зареєструватися' }).click();
    });
  });

  test('direct POST without confirmed_age_18 → 400 with field error', async ({ request, uniqueEmail }) => {
    const resp = await request.post('/api/v1/auth/register/', {
      data: {
        email: uniqueEmail, password: 'StrongPass123!', password2: 'StrongPass123!',
        agreed_to_terms: true, captcha_token: await captchaToken(request),
      },
    });
    expect(resp.status()).toBe(400);
    expect(Object.keys(await resp.json())).toContain('confirmed_age_18');
    // The account is not created: login with this email does not pass (401).
    const login = await request.post('/api/v1/auth/token/', {
      data: { email: uniqueEmail, password: 'StrongPass123!' },
    });
    expect(login.status()).toBe(401);
  });
});

test.describe('hasAnalyticsConsent and document version (1.14, without browser)', () => {
  // Playwright in CI (Node 20) cannot import the ESM module lib/consent.ts, so we transpile the real source
  // file
  // to CommonJS and run it here: the test checks the real code, not a copy of the logic.
  type ConsentModule = {
    registerLegalVersion: (v: string | null | undefined, reconsent?: boolean) => void;
    hasAnalyticsConsent: () => boolean;
  };
  const loadConsent = (): ConsentModule => {
    const src = readFileSync(path.join(__dirname, '..', 'lib', 'consent.ts'), 'utf8');
    const { outputText } = ts.transpileModule(src, {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
    });
    const mod = { exports: {} as Record<string, unknown> };
    new Function('module', 'exports', outputText)(mod, mod.exports);
    return mod.exports as unknown as ConsentModule;
  };
  // consent.ts does not depend on React: we substitute a minimal window with localStorage.
  const setup = (raw: string | null) => {
    const store = new Map<string, string>();
    if (raw !== null) store.set('cookie_consent', raw);
    (globalThis as unknown as { window: unknown }).window = {
      localStorage: {
        getItem: (k: string) => store.get(k) ?? null,
        setItem: (k: string, v: string) => void store.set(k, v),
        removeItem: (k: string) => void store.delete(k),
      },
      dispatchEvent: () => true,
      addEventListener: () => {},
      removeEventListener: () => {},
    };
  };
  const json = (level: string, version: string | null) => JSON.stringify({ level, version, ts: null });

  test('"all" applies when the version is the same or reconsent is not required', () => {
    const c = loadConsent();
    setup(json('all', 'v1'));
    c.registerLegalVersion('v2', false);
    expect(c.hasAnalyticsConsent()).toBe(true);
    c.registerLegalVersion('v1', true);
    expect(c.hasAnalyticsConsent()).toBe(true);
    setup('all'); // old value without version
    c.registerLegalVersion('', true);
    expect(c.hasAnalyticsConsent()).toBe(true);
  });

  test('"all" does not apply when the version changed and reconsent is required', () => {
    const c = loadConsent();
    setup(json('all', 'v1'));
    c.registerLegalVersion('v2', true);
    expect(c.hasAnalyticsConsent()).toBe(false);
    setup('all'); // without version too, we ask again
    c.registerLegalVersion('v2', true);
    expect(c.hasAnalyticsConsent()).toBe(false);
  });

  test('"necessary", empty and corrupted value: false', () => {
    const c = loadConsent();
    c.registerLegalVersion('v1', false);
    for (const raw of [json('necessary', 'v1'), null, '{broken']) {
      setup(raw);
      expect(c.hasAnalyticsConsent()).toBe(false);
    }
  });
});
