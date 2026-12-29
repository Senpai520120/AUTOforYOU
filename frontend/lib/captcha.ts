'use client';
/**
 * Captcha configuration and the shared form state (task 1.6, Н-33).
 *
 * The config is taken from GET /api/v1/auth/config/ at run time, not at build:
 * changing the Turnstile key does not need a Next rebuild.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { apiGet, ApiError } from '@/api/client';

export interface CaptchaConfig {
  provider: 'turnstile' | 'honeypot' | 'off';
  site_key: string;
  login_after_failures: number;
  on_login: boolean;
  /** Only for provider=honeypot: the signed form token (sent as captcha_token). */
  form_token?: string;
}

export interface AuthConfig {
  captcha: CaptchaConfig;
  email_verification_required: boolean;
  /** Sign-in via SSO (Keycloak, task SSO-1); an old backend does not return the field → no button. */
  oidc_enabled?: boolean;
  oidc_start_url?: string | null;
  /** Sign-in via Google and Telegram (9.68); null — disabled. */
  google_login_url?: string | null;
  telegram_login_url?: string | null;
}

/** config === null — still loading; error — the config was not received. */
export function useAuthConfig(): { config: AuthConfig | null; error: boolean; retry: () => void } {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
    apiGet<AuthConfig>('/api/v1/auth/config/')
      .then((c) => { if (alive) setConfig(c); })
      .catch(() => { if (alive) setError(true); });
    return () => { alive = false; };
  }, [attempt]);
  const retry = useCallback(() => { setError(false); setAttempt((n) => n + 1); }, []);
  return { config, error, retry };
}

/**
 * The captcha state of the form. `token === null` — cannot submit (the button is inactive);
 * '' — the captcha is off (provider=off). `bump()` is called after EACH server response.
 */
export function useCaptchaState() {
  const [token, setToken] = useState<string | null>(null);
  const [website, setWebsite] = useState('');
  const [resetKey, setResetKey] = useState(0);
  const [failed, setFailed] = useState(false);
  const bump = useCallback(() => setResetKey((k) => k + 1), []);
  const payload = useCallback(
    () => ({ ...(token ? { captcha_token: token } : {}), website }),
    [token, website],
  );
  return useMemo(
    () => ({ token, setToken, website, setWebsite, resetKey, bump, payload, failed, setFailed, ready: token !== null }),
    [token, website, resetKey, bump, payload, failed],
  );
}

/** Error text from the API response, without service fields. */
export function apiErrorText(err: unknown, fallback: string): string {
  if (!(err instanceof ApiError)) return fallback;
  const data = err.data as Record<string, unknown> | null;
  if (!data || typeof data !== 'object') return fallback;
  const parts: string[] = [];
  for (const [key, value] of Object.entries(data)) {
    if (key === 'code' || key === 'captcha_required') continue;
    if (Array.isArray(value)) parts.push(...value.map(String));
    else if (typeof value === 'string') parts.push(value);
  }
  return parts.length ? parts.join('. ') : fallback;
}

export function isCaptchaFailed(err: unknown): boolean {
  return err instanceof ApiError && (err.data as { code?: string } | null)?.code === 'captcha_failed';
}
