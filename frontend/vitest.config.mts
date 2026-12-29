import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

// Fast tests of the logic in lib/: no browser, no server. Screens are checked by Playwright (e2e/).
export default defineConfig({
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('.', import.meta.url)).replace(/[\\/]$/, ''),
      // The real package throws outside a React Server Components build.
      'server-only': fileURLToPath(new URL('./lib/testing/server-only.ts', import.meta.url)),
    },
  },
  test: {
    include: ['lib/**/*.test.{ts,tsx}', 'api/**/*.test.ts'],
    environment: 'jsdom',
    environmentOptions: { jsdom: { url: 'http://localhost/' } },
    // The tests must not depend on the time zone of the computer: the site always shows Kyiv time.
    env: { TZ: 'America/New_York' },
    unstubGlobals: true,
    unstubEnvs: true,
    restoreMocks: true,
  },
});
