/**
 * What of the sign-in settings changes the height of a form, read on the server so that the buttons and the
 * captcha have their place from the first paint. The one-time form token is not passed on.
 */
import 'server-only';
import type { AuthConfig, CaptchaConfig } from './captcha';
import { INTERNAL_API_URL, internalHeaders } from './config.server';

export type SignInLinks = Pick<AuthConfig, 'oidc_enabled' | 'oidc_start_url' | 'google_login_url' | 'telegram_login_url'>;
export type SignInHint = SignInLinks & { captcha: Pick<CaptchaConfig, 'provider' | 'on_login'> };

// The page must not wait for a slow backend: without the hint the browser loads the settings as before.
const HINT_TIMEOUT_MS = 2000;

export async function getSignInHint(): Promise<SignInHint | null> {
  try {
    const response = await fetch(`${INTERNAL_API_URL}/api/v1/auth/config/`, {
      headers: internalHeaders(),
      next: { revalidate: 60 },
      signal: AbortSignal.timeout(HINT_TIMEOUT_MS),
    });
    if (!response.ok) return null;
    const { oidc_enabled, oidc_start_url, google_login_url, telegram_login_url, captcha } = await response.json() as AuthConfig;
    return {
      oidc_enabled, oidc_start_url, google_login_url, telegram_login_url,
      captcha: { provider: captcha.provider, on_login: captcha.on_login },
    };
  } catch {
    return null;
  }
}
