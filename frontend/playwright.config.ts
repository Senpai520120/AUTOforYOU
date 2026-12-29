import { defineConfig, devices } from '@playwright/test';

/**
 * The tests run against the stack raised via docker compose:
 * nginx serves the site at http://localhost (port 80).
 * For dev mode (`npm run dev`) set E2E_BASE_URL=http://localhost:3000.
 *
 * Protection against running on production: the host must be on the whitelist, otherwise
 * an explicit E2E_ALLOW_REMOTE=1 is needed (only for @smoke).
 */
const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost';
const ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'nginx', 'frontend'];
const host = new URL(baseURL).hostname;
if (!ALLOWED_HOSTS.includes(host) && process.env.E2E_ALLOW_REMOTE !== '1') {
  throw new Error(
    `E2E_BASE_URL (${host}) не в білому списку (${ALLOWED_HOSTS.join(', ')}); ` +
      'для smoke задайте E2E_ALLOW_REMOTE=1',
  );
}

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,

  reporter: [
    ['list'],
    // open: 'never' — so the browser does not open by itself after each run.
    ['html', { open: 'never' }],
  ],

  use: {
    baseURL,
    locale: 'uk-UA',
    timezoneId: 'Europe/Kyiv',
    trace: 'retain-on-failure',
    video: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },

  // TLS stand (TLS_MODE=selfsigned, task 7.1): only security-headers.spec.ts, without sign-in
  // (NEXT_PUBLIC_API_URL is built for http); a self-signed certificate is allowed.
  projects: (process.env.E2E_TLS_STAND === '1'
    ? [
        {
          name: 'tls',
          testMatch: /security-headers\.spec\.ts/,
          use: { ...devices['Desktop Chrome'], ignoreHTTPSErrors: true },
        },
      ]
    : [
    { name: 'setup', testMatch: /.*\.setup\.ts/ },
    // Smoke after deploy (task 7.5): read-only, without sign-in (no dependency on setup) — suitable also for the
    // live site
    // (E2E_BASE_URL=https://... E2E_ALLOW_REMOTE=1 npx playwright test --project=smoke).
    {
      name: 'smoke',
      testMatch: /(^|[\/])smoke\.spec\.ts$/,
      use: { ...devices['Desktop Chrome'] },
    },
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
      grepInvert: /@mobile/,
      testIgnore: /(^|[\/])smoke\.spec\.ts$/, // this file is run by the smoke project
      dependencies: ['setup'],
    },
    {
      name: 'mobile-chrome',
      use: { ...devices['Pixel 7'] },
      grep: /@mobile/,
      dependencies: ['setup'],
    },
    {
      name: 'mobile-safari',
      use: { ...devices['iPhone 13'] },
      grep: /@mobile/,
      dependencies: ['setup'],
    },
    {
      name: 'firefox',
      use: { ...devices['Desktop Firefox'] },
      grep: /@smoke/,
      dependencies: ['setup'],
    },
  ]
  // Against someone else's host (E2E_ALLOW_REMOTE=1, e.g. the live site after deploy) only the read-only smoke
  // project runs:
  // the other projects sign in with test users and write data.
  ).filter((project) => process.env.E2E_ALLOW_REMOTE !== '1' || project.name === 'smoke'),
});
