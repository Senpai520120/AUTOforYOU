import { describe, expect, it, vi } from 'vitest';
import { firstParam } from './search-param';
import { getSignInHint } from './sign-in-hint.server';

const answer = (body: unknown, status = 200) => vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));

describe('getSignInHint', () => {
  it('keeps what sizes the form and drops the one-time token', async () => {
    vi.stubGlobal('fetch', answer({
      google_login_url: '/g', telegram_login_url: null, oidc_enabled: false, oidc_start_url: null,
      captcha: { provider: 'honeypot', on_login: false, form_token: 'secret' },
    }));
    expect(await getSignInHint()).toEqual({
      google_login_url: '/g', telegram_login_url: null, oidc_enabled: false, oidc_start_url: null,
      captcha: { provider: 'honeypot', on_login: false },
    });
  });

  it('is null when the backend refuses', async () => {
    vi.stubGlobal('fetch', answer({ captcha: { provider: 'off' } }, 500));
    expect(await getSignInHint()).toBeNull();
  });

  it('is null when the backend does not answer', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('down')));
    expect(await getSignInHint()).toBeNull();
  });
});

describe('firstParam', () => {
  it('reads as URLSearchParams.get does', () => {
    expect(firstParam({ next: ['/a', '/b'] }, 'next')).toBe('/a');
    expect(firstParam({ next: '' }, 'next')).toBe('');
    expect(firstParam({}, 'next')).toBeNull();
  });
});
