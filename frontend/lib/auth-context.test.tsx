import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, renderHook } from './testing/hook';
import { mockFetch, type Reply } from './testing/api';

const router = vi.hoisted(() => ({ refresh: vi.fn(), push: vi.fn(), replace: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => router, usePathname: () => '/me/deals' }));

import { AuthProvider, LoginError, useAuth } from './auth-context';
import { useRequireAuth } from './use-require-auth';
import { useSignedInAction } from './use-signed-in-action';

const API = 'http://localhost:8000/api/v1/auth';
const USER = { id: 1, email: 'a@x.test' };
const GONE = 'expires=Thu, 01 Jan 1970 00:00:00 GMT';
const session = (on: boolean) => { document.cookie = on ? 'has_session=1; path=/' : `has_session=; path=/; ${GONE}`; };
const assign = vi.fn();
const alert = vi.fn();
let unmount: (() => Promise<void>)[] = [];

/** Answers by the end of the address; the profile of a signed-in person by default. */
function server(answers: Record<string, Reply | (() => Reply)> = {}) {
  return mockFetch((url) => {
    const reply = answers[url.replace(API, '')] ?? (url.endsWith('/profile/') ? { body: USER } : { body: {} });
    return typeof reply === 'function' ? reply() : reply;
  });
}
const called = (mock: ReturnType<typeof mockFetch>, end: string) => mock.mock.calls.filter(([url]) => String(url).endsWith(end));
async function mount<R>(hook: () => R) {
  const h = await renderHook(hook, undefined, (children) => <AuthProvider>{children}</AuthProvider>);
  unmount.push(h.unmount);
  return h;
}

beforeEach(() => {
  document.cookie = 'csrftoken=t; path=/';
  document.cookie = `afy_sso=; path=/; ${GONE}`;
  session(true);
  window.localStorage.clear();
  vi.clearAllMocks();
  vi.stubGlobal('location', { href: 'http://localhost/', origin: 'http://localhost', host: 'localhost', pathname: '/me/deals', search: '?page=2', assign });
  vi.stubGlobal('alert', alert);
});
afterEach(async () => { for (const stop of unmount) await stop(); unmount = []; });

describe('who is on the page', () => {
  it('nobody is known until the server answers, then the person', async () => {
    server();
    window.localStorage.setItem('access', 'old');
    window.localStorage.setItem('refresh', 'old');
    window.localStorage.setItem('listing_draft:1', '{"savedAt":9999999999999,"fields":{}}');
    window.localStorage.setItem('listing_draft:2', '{"savedAt":9999999999999,"fields":{}}');
    const auth = await mount(useAuth);
    expect(auth.seen[0]).toMatchObject({ user: null, loading: true, checkFailed: false });
    expect(auth.current()).toMatchObject({ user: USER, loading: false, checkFailed: false });
    // Old tokens and the draft of another account are erased.
    expect(Object.keys(window.localStorage)).toEqual(['listing_draft:1']);
  });
  it('a guest is known without a request', async () => {
    session(false);
    // A draft that is too old must not wait on a shared computer.
    window.localStorage.setItem('listing_draft:1', '{"savedAt":1,"fields":{}}');
    const fetch = server();
    expect((await mount(useAuth)).current()).toMatchObject({ user: null, loading: false, checkFailed: false });
    expect(fetch).not.toHaveBeenCalled();
    expect(window.localStorage).toHaveLength(0);
  });
  it('a failure of the server is not a guest, and a retry helps', async () => {
    let up = false;
    server({ '/profile/': () => (up ? { body: USER } : { status: 500, body: {} }) });
    const auth = await mount(useAuth);
    expect(auth.current()).toMatchObject({ user: null, loading: true, checkFailed: true });
    up = true;
    await act(() => auth.current().refreshUser());
    expect(auth.current()).toMatchObject({ user: USER, loading: false, checkFailed: false });
    up = false;
    await act(() => auth.current().refreshUser());
    expect(auth.current()).toMatchObject({ user: USER, loading: false, checkFailed: false });
  });
  it('a session ended by the server is a guest', async () => {
    server({ '/profile/': () => { session(false); return { status: 500, body: {} }; } });
    expect((await mount(useAuth)).current()).toMatchObject({ user: null, loading: false, checkFailed: false });
  });
  it('the page follows the session while it is open', async () => {
    server();
    const auth = await mount(useAuth);
    window.dispatchEvent(new Event('auth:refreshed'));
    expect(router.refresh).toHaveBeenCalledOnce();
    await act(async () => { window.dispatchEvent(new Event('auth:expired')); });
    expect(auth.current().user).toBeNull();
    await unmount.pop()!();
    window.dispatchEvent(new Event('auth:refreshed'));
    expect(router.refresh).toHaveBeenCalledOnce();
  });
  it('without the provider the mistake is named', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    await expect(renderHook(useAuth, undefined)).rejects.toThrow('useAuth must be inside AuthProvider');
  });
});

describe('sign in', () => {
  it('sends what was typed and reads the profile', async () => {
    session(false);
    const fetch = server({ '/token/': () => { session(true); return { body: {} }; } });
    const auth = await mount(useAuth);
    await act(() => auth.current().login('a@x.test', 'pass', { captcha_token: 'c' }));
    expect(JSON.parse(String(called(fetch, '/token/')[0][1]!.body))).toEqual({ email: 'a@x.test', password: 'pass', captcha_token: 'c' });
    expect(auth.current().user).toEqual(USER);
  });
  const WRONG = 'Невірний email або пароль';
  it.each([
    [{ status: 400, body: { code: 'captcha_failed' } }, 'Перевірку не пройдено. Спробуйте ще раз.', true],
    [{ status: 401, body: { code: 'account_blocked', detail: 'Заблоковано до 1 січня' } }, 'Заблоковано до 1 січня', false],
    [{ status: 401, body: { code: 'account_blocked', captcha_required: true } }, 'Акаунт заблоковано. Зверніться до підтримки', true],
    [{ status: 401, body: { captcha_required: true } }, WRONG, true], [{ status: 401, body: {} }, WRONG, undefined], [{ status: 400, body: {} }, WRONG, undefined], [{ status: 401, text: 'null' }, WRONG, undefined], [{ status: 400, text: 'null' }, WRONG, undefined],
    [{ status: 401, body: { code: 'captcha_failed' } }, WRONG, undefined], [{ status: 400, body: { code: 'account_blocked', detail: 'x', captcha_required: true } }, WRONG, undefined],
    [{ status: 429, body: { retry_after: 61 } }, 'Забагато спроб. Спробуйте через 2 хв.', undefined], [{ status: 429, body: { retry_after: 0 } }, 'Забагато спроб. Спробуйте пізніше.', undefined], [{ status: 429, body: { retry_after: -61 } }, 'Забагато спроб. Спробуйте пізніше.', undefined],
    [{ status: 429, text: 'null' }, 'Забагато спроб. Спробуйте пізніше.', undefined], [{ status: 429, body: { retry_after: 'x' } }, 'Забагато спроб. Спробуйте пізніше.', undefined],
    [{ status: 503, body: {} }, 'Сервіс тимчасово недоступний', undefined], [new Error('down'), 'Сервіс тимчасово недоступний', undefined],
  ] as [Reply, string, boolean | undefined][])('%j → %s', async (reply, message, captcha) => {
    session(false);
    server({ '/token/': reply });
    const auth = await mount(useAuth);
    const error = await auth.current().login('a@x.test', 'pass').catch((e: unknown) => e) as LoginError;
    expect(error.message).toBe(message);
    expect(error instanceof LoginError ? error.captchaRequired : undefined).toBe(captcha);
  });
});

describe('sign out', () => {
  it.each([{ body: {} }, { status: 400, body: {} }])('leaves nothing on a shared computer: %j', async (reply) => {
    const fetch = server({ '/token/logout/': reply });
    const auth = await mount(useAuth);
    window.localStorage.setItem('listing_draft:1', 'x');
    await auth.current().logout();
    expect(assign).toHaveBeenCalledExactlyOnceWith('/');
    expect(window.localStorage.getItem('listing_draft:1')).toBeNull();
    expect(called(fetch, '/oidc/logout/')).toHaveLength(0);
    expect(alert).not.toHaveBeenCalled();
  });
  it.each([{ status: 403, body: {} }, { status: 500, body: {} }, new Error('down')])('that failed is not pretended: %j', async (reply) => {
    server({ '/token/logout/': reply });
    const auth = await mount(useAuth);
    window.localStorage.setItem('listing_draft:1', 'x');
    await auth.current().logout();
    expect(alert).toHaveBeenCalledOnce();
    expect(assign).not.toHaveBeenCalled();
    expect(window.localStorage.getItem('listing_draft:1')).toBe('x');
  });
  it('through SSO also ends the session there', async () => {
    document.cookie = 'afy_sso=1; path=/';
    // The server drops the hint together with the session.
    server({ '/token/logout/': () => { document.cookie = `afy_sso=; path=/; ${GONE}`; return { body: {} }; }, '/oidc/logout/': { body: { redirect_url: 'https://sso.example/out' } } });
    const auth = await mount(useAuth);
    await auth.current().logout();
    expect(assign).toHaveBeenCalledExactlyOnceWith('https://sso.example/out');
    document.cookie = 'afy_sso=1; path=/';
    server({ '/oidc/logout/': { status: 500, body: {} } });
    await auth.current().logout();
    expect(alert).toHaveBeenCalledOnce();
    expect(assign).toHaveBeenLastCalledWith('/');
  });
  it('on all devices', async () => {
    const fetch = server({ '/token/logout-all/': () => ({ body: {} }) });
    const auth = await mount(useAuth);
    window.localStorage.setItem('listing_draft:1', 'x');
    await act(() => auth.current().logoutAll());
    expect(called(fetch, '/token/logout-all/')).toHaveLength(1);
    expect(auth.current().user).toBeNull();
    expect(window.localStorage.getItem('listing_draft:1')).toBeNull();
    expect(assign).toHaveBeenCalledExactlyOnceWith('/login');
    server({ '/token/logout-all/': { status: 500, body: {} } });
    await expect(auth.current().logoutAll()).rejects.toMatchObject({ status: 500 });
    expect(assign).toHaveBeenCalledOnce();
  });
});

describe('pages and buttons for a signed-in person', () => {
  it('a guest is sent to sign in and back, a person stays', async () => {
    server();
    await mount(useRequireAuth);
    expect(router.replace).not.toHaveBeenCalled();
    session(false);
    await mount(useRequireAuth);
    expect(router.replace).toHaveBeenCalledExactlyOnceWith('/login?next=%2Fme%2Fdeals%3Fpage%3D2');
  });
  it('a click before the answer waits for it and runs once', async () => {
    let answer: (reply: Reply) => void = () => {};
    mockFetch(() => new Promise<Reply>((done) => { answer = done; }));
    const button = await mount(() => useSignedInAction());
    const action = vi.fn();
    button.current()(action);
    expect(action).not.toHaveBeenCalled();
    await act(async () => { answer({ body: USER }); });
    expect(action).toHaveBeenCalledOnce();
    expect(router.push).not.toHaveBeenCalled();
    button.current()(action);
    expect(action).toHaveBeenCalledTimes(2);
  });
  it('a guest goes to sign in, back here only when asked', async () => {
    session(false);
    server();
    const action = vi.fn();
    (await mount(() => useSignedInAction())).current()(action);
    expect(router.push).toHaveBeenLastCalledWith('/login');
    (await mount(() => useSignedInAction({ returnHere: true }))).current()(action);
    expect(router.push).toHaveBeenLastCalledWith('/login?next=%2Fme%2Fdeals%3Fpage%3D2');
    expect(action).not.toHaveBeenCalled();
  });
});
