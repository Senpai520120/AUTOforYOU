/**
 * The single place for the site and API addresses (task 6.4, 08-C5/11-C9).
 *
 * NEXT_PUBLIC_API_URL and NEXT_PUBLIC_SITE_URL are baked into the build: after a change the front end must
 * be rebuilt.
 * The NEXT_PUBLIC_* variables must be referenced literally (Next substitutes them as text), so the variables
 * are read
 * below one by one. Without the variable `next build` fails with an explanation; the localhost fallback
 * remains only for development.
 */
const IS_BUILD = process.env.NEXT_PHASE === 'phase-production-build';

function fromEnv(name: string, value: string | undefined, devFallback: string): string {
  const v = (value ?? '').trim();
  if (v) return v.replace(/\/+$/, '');
  if (IS_BUILD) {
    throw new Error(
      `Не задано ${name}. Для production-збірки вкажіть повну адресу (наприклад https://example.com) ` +
        'у .env або build-arg і пересберіть фронтенд.',
    );
  }
  return devFallback;
}

/** The API address for the browser. */
export const API_URL = fromEnv('NEXT_PUBLIC_API_URL', process.env.NEXT_PUBLIC_API_URL, 'http://localhost:8000');

/** The public address of the site (canonical, sitemap, Open Graph). */
export const SITE_URL = fromEnv('NEXT_PUBLIC_SITE_URL', process.env.NEXT_PUBLIC_SITE_URL, 'http://localhost:3000');
