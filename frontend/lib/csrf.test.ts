import { beforeEach, describe, expect, it, vi } from 'vitest';
import { mockFetch } from './testing/api';

let csrf: typeof import('./csrf');
const setCookie = (text: string) => { document.cookie = `${text}; path=/`; };
beforeEach(async () => {
  for (const name of ['csrftoken', 'other', 'has_session', 'afy_sso', 'xcsrftoken']) setCookie(`${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT`);
  vi.resetModules();
  csrf = await import('./csrf');
});

it('a cookie is found by its whole name, with = and escaped signs inside', () => {
  setCookie('xcsrftoken=wrong');
  setCookie('other=a=b%20c');
  expect(csrf.readCookie('other')).toBe('a=b c');
  expect(csrf.readCsrfCookie()).toBeNull();
  setCookie('csrftoken=right');
  expect(csrf.readCsrfCookie()).toBe('right');
});

describe('the token', () => {
  it('of the cookie is used without a request', async () => {
    setCookie('csrftoken=right');
    const fetch = mockFetch(() => ({}));
    expect(await csrf.getCsrfToken()).toBe('right');
    expect(fetch).not.toHaveBeenCalled();
  });
  it('is asked for once for all who need it, and again next time', async () => {
    const fetch = mockFetch(async () => { await Promise.resolve(); setCookie('csrftoken=new'); return {}; });
    expect(await Promise.all([csrf.getCsrfToken(), csrf.getCsrfToken()])).toEqual(['new', 'new']);
    expect(fetch).toHaveBeenCalledExactlyOnceWith('http://localhost:8000/api/v1/auth/csrf/', { credentials: 'include', signal: expect.any(AbortSignal) });
    setCookie('csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT');
    await csrf.getCsrfToken();
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it('is null when the server does not answer', async () => {
    mockFetch(() => new Error('down'));
    expect(await csrf.getCsrfToken()).toBeNull();
  });
});

it('hints of a session are exact values, not just any cookie', async () => {
  const hint = await import('./session-hint');
  expect([hint.hasSessionHint(), hint.hasSsoHint()]).toEqual([false, false]);
  setCookie('has_session=0');
  expect(hint.hasSessionHint()).toBe(false);
  setCookie('has_session=1');
  expect([hint.hasSessionHint(), hint.hasSsoHint()]).toEqual([true, false]);
  setCookie('afy_sso=1');
  expect(hint.hasSsoHint()).toBe(true);
});
