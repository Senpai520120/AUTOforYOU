import { expect, type APIRequestContext } from '@playwright/test';

// The server rejects a form token younger than CAPTCHA_MIN_FILL_SECONDS=3.
const MIN_FILL_MS = 3200;

/**
 * `count` captcha tokens for direct API requests of the e2e stack. The stack has no Turnstile keys, so the
 * honeypot
 * applies: the form token from /auth/config/ is ONE-TIME (one token — one request) and is valid no earlier
 * than 3 s
 * after issue. All tokens are requested together, with one wait.
 */
export async function captchaTokens(request: APIRequestContext, count: number): Promise<string[]> {
  const tokens: string[] = [];
  let honeypot = false;
  for (let i = 0; i < count; i++) {
    const resp = await request.get('/api/v1/auth/config/');
    expect(resp.status()).toBe(200);
    const { captcha } = (await resp.json()) as { captcha: { provider: string; form_token?: string } };
    honeypot = captcha.provider === 'honeypot';
    tokens.push(honeypot ? (captcha.form_token ?? '') : '');
  }
  // The only place to wait: the token must "mature" on the server, and there is no event to wait for.
  if (honeypot && count > 0) await new Promise((r) => setTimeout(r, MIN_FILL_MS));
  return tokens;
}

export async function captchaToken(request: APIRequestContext): Promise<string> {
  return (await captchaTokens(request, 1))[0];
}

/** Registration via API (for tests that need a new unverified account). */
export async function registerViaApi(request: APIRequestContext, email: string, password: string) {
  const resp = await request.post('/api/v1/auth/register/', {
    data: {
      email, password, password2: password,
      agreed_to_terms: true, confirmed_age_18: true,
      captcha_token: await captchaToken(request),
    },
  });
  expect(resp.status()).toBe(201);
}
