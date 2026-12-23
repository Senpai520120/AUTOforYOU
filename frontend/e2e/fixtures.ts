import { test as base, request as pwRequest, type APIRequestContext, type BrowserContext, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';
import { CalculatorPage } from './pages/CalculatorPage';
import { Header } from './pages/Header';
import { LoginPage } from './pages/LoginPage';

export type Role = 'buyer' | 'seller' | 'dealer' | 'staff' | 'broker' | 'fakeadmin' | 'lifecycle';

export const storageStatePath = (role: Role) => path.join(__dirname, '.auth', `${role}.json`);

/** The visitor has already answered the cookie banner, so it does not cover the page. For contexts and pages opened by hand. */
export const answerCookieBanner = (target: BrowserContext | Page) =>
  target.addInitScript(() => window.localStorage.setItem('cookie_consent', 'necessary'));

type Options = {
  /** The banner is answered in every test. `test.use({ cookieBanner: true })` shows it again. */
  cookieBanner: boolean;
};

type Fixtures = {
  /** Page objects of the test's own page. For a page opened by hand: `new LoginPage(page)`. */
  loginPage: LoginPage;
  calculatorPage: CalculatorPage;
  header: Header;
  /** API-контекст з токеном ролі (Bearer — без cookie, тож CSRF не потрібен). */
  api: (role: Role) => Promise<APIRequestContext>;
  /** Унікальний email на тестовому домені. */
  uniqueEmail: string;
  /** Шлях до storageState ролі: test.use({ storageState: storageStatePath('buyer') }). */
  asRole: (role: Role) => string;
};

type StoredCookie = { name: string; value: string };

export const test = base.extend<Options & Fixtures>({
  cookieBanner: [false, { option: true }],
  context: async ({ context, cookieBanner }, use) => {
    if (!cookieBanner) await answerCookieBanner(context);
    await use(context);
  },
  // A route handler still in flight when a test ends fails the NEXT test ("route.fetch: Test ended").
  page: async ({ page }, use) => {
    await use(page);
    await page.unrouteAll({ behavior: 'ignoreErrors' });
  },
  loginPage: async ({ page }, use) => { await use(new LoginPage(page)); },
  calculatorPage: async ({ page }, use) => { await use(new CalculatorPage(page)); },
  header: async ({ page }, use) => { await use(new Header(page)); },
  api: async ({ baseURL }, use) => {
    const contexts: APIRequestContext[] = [];
    await use(async (role) => {
      const state = JSON.parse(fs.readFileSync(storageStatePath(role), 'utf-8'));
      // Значення httpOnly-cookie access — той самий JWT, що приймає заголовок Bearer.
      const access = (state.cookies ?? []).find((c: StoredCookie) => c.name === 'access')?.value;
      const ctx = await pwRequest.newContext({
        baseURL,
        extraHTTPHeaders: access ? { Authorization: `Bearer ${access}` } : {},
      });
      contexts.push(ctx);
      return ctx;
    });
    await Promise.all(contexts.map((c) => c.dispose()));
  },
  // eslint-disable-next-line no-empty-pattern
  uniqueEmail: async ({}, use, testInfo) => {
    await use(`e2e-${Date.now()}-${testInfo.workerIndex}@e2e.test`);
  },
  // eslint-disable-next-line no-empty-pattern
  asRole: async ({}, use) => {
    await use(storageStatePath);
  },
});

export { expect } from '@playwright/test';
