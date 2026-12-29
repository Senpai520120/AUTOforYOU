import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { FocusEvent } from 'react';
import { act, renderHook } from './testing/hook';
import { mockFetch, type Reply } from './testing/api';

const path = vi.hoisted(() => ({ now: '/me' }));
vi.mock('next/navigation', () => ({ usePathname: () => path.now }));
const trackEvent = vi.hoisted(() => vi.fn());
vi.mock('@/lib/analytics', () => ({ trackEvent }));

import { useAuthConfig, useCaptchaState } from './captcha';
import { useFieldValidation } from './field-validity';
import { useHydrated } from './use-hydrated';
import { useIsPublishedMaster } from './use-is-published-master';
import { useSingleFlight } from './use-single-flight';
import { useFeedUnseen } from './useFeedUnseen';
import { usePaginatedList } from './usePaginatedList';
import { NO_PHONE_TEXT, PHONE_BLOCK_ID, usePhoneReveal } from './usePhoneReveal';
import { useVisibleInterval } from './useVisibleInterval';

let visibility: DocumentVisibilityState = 'visible';
const show = (state: DocumentVisibilityState) => { visibility = state; document.dispatchEvent(new Event('visibilitychange')); };
beforeEach(() => { visibility = 'visible'; path.now = '/me'; vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility); });
afterEach(() => { vi.useRealTimers(); });
/** A promise that a test finishes by hand. */
function later<T>() {
  let done!: (value: T) => void;
  let fail!: (error: unknown) => void;
  const promise = new Promise<T>((a, b) => { done = a; fail = b; });
  return { promise, done, fail };
}

describe('a repeated request', () => {
  it('runs only while the tab is looked at, and at once on coming back', async () => {
    vi.useFakeTimers();
    const [first, second] = [vi.fn(), vi.fn()];
    const h = await renderHook(({ cb, on }: { cb: () => void; on: boolean }) => useVisibleInterval(cb, 1000, on), { cb: first, on: true });
    vi.advanceTimersByTime(2000);
    expect(first).toHaveBeenCalledTimes(2);
    await h.render({ cb: second, on: true });
    show('hidden');
    vi.advanceTimersByTime(5000);
    expect(second).not.toHaveBeenCalled();
    show('visible');
    expect(second).toHaveBeenCalledTimes(1);
    show('visible');
    vi.advanceTimersByTime(1000);
    expect(second).toHaveBeenCalledTimes(3);
    await h.render({ cb: second, on: false });
    show('visible');
    vi.advanceTimersByTime(5000);
    expect(second).toHaveBeenCalledTimes(3);
    await h.render({ cb: second, on: true });
    await h.unmount();
    show('visible');
    vi.advanceTimersByTime(5000);
    expect(second).toHaveBeenCalledTimes(3);
    expect(vi.getTimerCount()).toBe(0);
  });
  it('a tab opened in the background waits', async () => {
    vi.useFakeTimers();
    visibility = 'hidden';
    const cb = vi.fn();
    await renderHook(() => useVisibleInterval(cb, 1000), undefined);
    expect(vi.getTimerCount()).toBe(0);
    show('visible');
    expect(cb).toHaveBeenCalledOnce();
  });
});

it('a double click runs the action once', async () => {
  const run = (await renderHook(() => useSingleFlight(), undefined)).current();
  const slow = later<void>();
  const action = vi.fn(() => slow.promise);
  const first = run(action);
  await run(action);
  expect(action).toHaveBeenCalledOnce();
  slow.done();
  await first;
  await expect(run(() => { throw new Error('x'); })).rejects.toThrow('x');
  await run(action);
  expect(action).toHaveBeenCalledTimes(2);
});

it('the page knows that it is alive', async () => expect((await renderHook(useHydrated, undefined)).current()).toBe(true));

describe('a master', () => {
  it.each([[{ body: { status: 'published' } }, true], [{ body: { status: 'draft' } }, false], [{ status: 404, body: {} }, false]] as [Reply, boolean][])('%j', async (reply, published) => {
    const fetch = mockFetch(() => reply);
    const h = await renderHook<boolean, boolean | null>(useIsPublishedMaster, false);
    expect(h.current()).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
    await h.render(true);
    expect(h.current()).toBe(published);
  });
  it('the number of new requests', async () => {
    vi.useFakeTimers();
    let reply: Reply = { body: { count: 3 } };
    const fetch = mockFetch(() => reply);
    const h = await renderHook<boolean, number>(useFeedUnseen, false);
    expect([h.current(), fetch.mock.calls.length]).toEqual([0, 0]);
    await h.render(true);
    expect(h.current()).toBe(3);
    path.now = '/me/master-requests/feed';
    await h.render(true);
    expect([h.current(), fetch.mock.calls.length]).toEqual([0, 2]);
    path.now = '/me';
    await h.render(true);
    reply = { body: { count: 7 } };
    await act(async () => { await vi.advanceTimersByTimeAsync(30000); });
    expect(h.current()).toBe(7);
    reply = { status: 404, body: {} };
    await act(async () => { await vi.advanceTimersByTimeAsync(30000); });
    expect(h.current()).toBe(0);
    await h.unmount();
  });
});

describe('the check against robots', () => {
  it('its settings, a failure and a retry', async () => {
    let reply: Reply = { status: 500, body: {} };
    mockFetch(() => reply);
    const h = await renderHook(useAuthConfig, undefined);
    expect(h.seen[0]).toMatchObject({ config: null, error: false });
    expect(h.current()).toMatchObject({ config: null, error: true });
    reply = { body: { captcha: { provider: 'off' } } };
    await act(async () => { h.current().retry(); });
    expect(h.current()).toMatchObject({ config: { captcha: { provider: 'off' } }, error: false });
  });
  it('the form may be sent only with an answer', async () => {
    const h = await renderHook(useCaptchaState, undefined);
    expect(h.current()).toMatchObject({ token: null, website: '', resetKey: 0, failed: false, ready: false });
    expect(h.current().payload()).toEqual({ website: '' });
    await act(async () => { h.current().setToken(''); });
    expect([h.current().ready, h.current().payload()]).toEqual([true, { website: '' }]);
    await act(async () => { h.current().setToken('t'); h.current().setWebsite('w'); h.current().bump(); });
    expect([h.current().payload(), h.current().resetKey]).toEqual([{ captcha_token: 't', website: 'w' }, 1]);
  });
});

it('settings of the site are asked for once a minute, a failure is not kept', async () => {
  vi.useFakeTimers();
  vi.resetModules();
  const { fetchSiteSettings } = await import('./site-settings-client');
  let reply: Reply = { status: 500, body: {} };
  const fetch = mockFetch(() => reply);
  await expect(fetchSiteSettings()).rejects.toMatchObject({ status: 500 });
  reply = { body: { a: 1 } };
  expect(await Promise.all([fetchSiteSettings(), fetchSiteSettings()])).toEqual([{ a: 1 }, { a: 1 }]);
  vi.advanceTimersByTime(59_999);
  await fetchSiteSettings();
  expect(fetch).toHaveBeenCalledTimes(2);
  vi.advanceTimersByTime(1);
  await fetchSiteSettings();
  await fetchSiteSettings(true);
  expect(fetch).toHaveBeenCalledTimes(4);
  // An old failure does not throw away a newer answer.
  const slow = later<Reply>();
  mockFetch(() => slow.promise);
  const old = fetchSiteSettings(true);
  const fresh = mockFetch(() => ({ body: { a: 2 } }));
  await fetchSiteSettings(true);
  slow.done({ status: 500, body: {} });
  await expect(old).rejects.toBeTruthy();
  expect(await fetchSiteSettings()).toEqual({ a: 2 });
  expect(fresh).toHaveBeenCalledOnce();

  const { useSiteConfig } = await import('./use-site-config');
  const h = await renderHook(useSiteConfig, undefined);
  expect([h.seen[0], h.current()]).toEqual([undefined, { a: 2 }]);
  vi.advanceTimersByTime(60_000);
  mockFetch(() => ({ status: 500, body: {} }));
  expect((await renderHook(useSiteConfig, undefined)).current()).toBeNull();
});

describe('an error of a field', () => {
  it('appears after leaving it and goes away with the first good letter', async () => {
    const h = await renderHook(useFieldValidation, undefined);
    document.body.innerHTML = '<input name="email" type="email" required>';
    const el = document.querySelector('input')!;
    const blur = () => act(async () => { h.current().onBlur({ currentTarget: el } as FocusEvent<HTMLInputElement>); });
    const type = (value: string) => act(async () => { el.value = value; h.current().recheck(el); });
    await blur();
    expect(h.current().errors).toEqual({});
    await type('name');
    expect(h.current().errors).toEqual({});
    await blur();
    expect(h.current().errors).toEqual({ email: 'Не вистачає @ в адресі' });
    await type('name@');
    expect(h.current().errors).toEqual({ email: 'Не вистачає @ в адресі' });
    const renders = h.seen.length;
    await type('name@');
    expect(h.seen.length).toBe(renders);
    await type('name@x.test');
    expect(h.current().errors).toEqual({ email: '' });
    await act(async () => { h.current().setErrors({ email: 'Зайнято' }); });
    el.value = '';
    await blur();
    expect(h.current().errors).toEqual({ email: 'Заповніть це поле' });
  });
});

describe('the phone of a seller', () => {
  type Props = { guest: boolean; wait: boolean };
  const mount = (p: Props) => renderHook(({ guest, wait }: Props) => usePhoneReveal(5, guest, wait), p);
  const scroll = vi.fn();
  beforeEach(() => { scroll.mockClear(); trackEvent.mockClear(); HTMLElement.prototype.scrollIntoView = scroll; document.body.innerHTML = `<div id="${PHONE_BLOCK_ID}"></div>`; });

  it('a person gets it with one request', async () => {
    const answer = later<Reply>();
    const fetch = mockFetch(() => answer.promise);
    const h = await mount({ guest: false, wait: false });
    expect(h.current()).toMatchObject({ phone: null, loading: false, error: '', guestOpen: false });
    await act(async () => { void h.current().reveal(); void h.current().reveal(); });
    expect(h.current().loading).toBe(true);
    await act(async () => { answer.done({ body: { contact_phone: '+380671234567' } }); });
    expect(h.current()).toMatchObject({ phone: '+380671234567', loading: false });
    await act(() => h.current().reveal());
    expect(fetch).toHaveBeenCalledExactlyOnceWith('http://localhost:8000/api/v1/local/listings/5/contact/', expect.anything());
    expect(scroll).not.toHaveBeenCalled();
  });
  it('no number, a refusal, another try', async () => {
    let reply: Reply = { status: 429, body: { detail: 'Ліміт на сьогодні' } };
    mockFetch(() => reply);
    const h = await mount({ guest: false, wait: false });
    await act(() => h.current().reveal());
    expect(h.current()).toMatchObject({ phone: null, error: 'Ліміт на сьогодні', loading: false });
    expect(scroll).toHaveBeenCalledWith({ behavior: 'smooth', block: 'center' });
    reply = { body: { contact_phone: '' } };
    await act(() => h.current().reveal());
    expect(h.current()).toMatchObject({ phone: null, error: NO_PHONE_TEXT, loading: false });
    expect(trackEvent).not.toHaveBeenCalled();
    reply = { body: { contact_phone: '+380671234567' } };
    await act(() => h.current().reveal());
    expect(h.current()).toMatchObject({ phone: '+380671234567', error: '' });
  });
  it('a guest passes the check first', async () => {
    const fetch = mockFetch(() => ({ body: {} }));
    const h = await mount({ guest: true, wait: false });
    await act(() => h.current().reveal());
    expect([h.current().guestOpen, fetch.mock.calls.length, scroll.mock.calls.length]).toEqual([true, 0, 1]);
    await act(async () => { h.current().onGuestPhone('+380'); });
    expect(h.current().phone).toBe('+380');
  });
  it('a click before the sign-in check is not lost', async () => {
    const fetch = mockFetch(() => ({ body: { contact_phone: '+380' } }));
    const h = await mount({ guest: true, wait: true });
    await act(() => h.current().reveal());
    expect([h.current().guestOpen, fetch.mock.calls.length]).toEqual([false, 0]);
    await h.render({ guest: false, wait: false });
    expect(h.current().phone).toBe('+380');
    await h.render({ guest: false, wait: true });
    await h.render({ guest: false, wait: false });
    expect(fetch).toHaveBeenCalledOnce();
  });
});

describe('a list with «show more»', () => {
  type Row = { id: number };
  /** A list on the server, cut into pages. */
  const source = (size: number, rows: { now: number[] }) => vi.fn(async (page: number) => {
    const results = rows.now.slice((page - 1) * size, page * size).map((id) => ({ id }));
    if (page > 1 && !results.length) throw new Error('404');
    return { count: rows.now.length, next: page * size < rows.now.length ? 'next' : null, previous: null, results };
  });
  type Fetch = ReturnType<typeof source>;
  const mount = (fetchPage: Fetch, keepAs?: string) => renderHook((f: Fetch) => usePaginatedList<Row>(f, keepAs), fetchPage);
  const ids = (h: { current: () => { items: Row[] } }) => h.current().items.map((r) => r.id);

  it('goes page by page to the end', async () => {
    const fetch = source(2, { now: [1, 2, 3, 4, 5] });
    const h = await mount(fetch);
    expect(h.current()).toMatchObject({ busy: true, items: [], hasNext: false, error: null, loadingMore: false, moreError: null });
    await act(async () => { h.current().load(); });
    expect([ids(h), h.current().hasNext, h.current().busy]).toEqual([[1, 2], true, false]);
    await act(() => h.current().loadMore());
    await act(() => h.current().loadMore());
    expect([ids(h), h.current().hasNext, h.current().loadingMore]).toEqual([[1, 2, 3, 4, 5], false, false]);
    expect(fetch.mock.calls.map(([p]) => p)).toEqual([1, 2, 3]);
  });
  it('a removed row does not make it skip one, added rows do not repeat', async () => {
    const rows = { now: [1, 2, 3, 4, 5, 6] };
    const h = await mount(source(2, rows));
    await act(async () => { h.current().load(); });
    rows.now = [2, 3, 4, 5, 6];
    await act(async () => { h.current().setItems((prev) => prev.filter((r) => r.id !== 1)); });
    await act(() => h.current().loadMore());
    expect(ids(h)).toEqual([2, 3]);
    rows.now = [11, 12, 2, 3, 4, 5, 6];
    await act(() => h.current().loadMore());
    expect(ids(h)).toEqual([2, 3, 4, 5]);
  });
  it('failures keep the rows and say so', async () => {
    const rows = { now: [1, 2, 3] };
    const fetch = source(2, rows);
    const h = await mount(fetch);
    fetch.mockRejectedValueOnce(new Error('down'));
    await act(async () => { h.current().load(); });
    expect(h.current()).toMatchObject({ busy: false, error: new Error('down') });
    await act(async () => { h.current().load(); });
    expect([ids(h), h.current().error]).toEqual([[1, 2], null]);
    fetch.mockRejectedValueOnce(new Error('down'));
    await act(() => h.current().loadMore());
    expect([ids(h), h.current().moreError, h.current().loadingMore]).toEqual([[1, 2], "Немає з'єднання з сервером", false]);
    await act(() => h.current().loadMore());
    expect([ids(h), h.current().moreError]).toEqual([[1, 2, 3], null]);
  });
  it('refresh reads the same number of pages again', async () => {
    const rows = { now: [1, 2, 3, 4, 5] };
    const fetch = source(2, rows);
    const h = await mount(fetch);
    await act(async () => { h.current().load(); });
    await act(() => h.current().loadMore());
    rows.now = [9, 1, 2, 3];
    fetch.mockClear();
    await act(() => h.current().refresh());
    expect([ids(h), h.current().hasNext, fetch.mock.calls.length]).toEqual([[9, 1, 2, 3], false, 2]);
  });
  it('another list: a late answer of the previous one is dropped', async () => {
    const slow = later<Awaited<ReturnType<Fetch>>>();
    const first = vi.fn(() => slow.promise) as unknown as Fetch;
    const second = source(2, { now: [7] });
    const h = await mount(first);
    await act(async () => { h.current().load(); });
    await h.render(second);
    expect(h.current().busy).toBe(true);
    await act(async () => { h.current().load(); });
    await act(async () => { slow.done({ count: 1, next: null, previous: null, results: [{ id: 1 }] }); });
    expect([ids(h), h.current().busy, h.current().hasNext]).toEqual([[7], false, false]);
  });
  it('a late failure of the previous list is dropped too', async () => {
    const slow = later<Awaited<ReturnType<Fetch>>>();
    const h = await mount(vi.fn(() => slow.promise) as unknown as Fetch);
    await act(async () => { h.current().load(); });
    await h.render(source(2, { now: [7] }));
    await act(async () => { h.current().load(); });
    await act(async () => { slow.fail(new Error('late')); });
    expect([ids(h), h.current().error]).toEqual([[7], null]);
  });
  it('«back» finds the same rows at once and reads all shown pages again', async () => {
    const rows = { now: [1, 2, 3, 4, 5] };
    const fetch = source(2, rows);
    const h = await mount(fetch, 'ads:1');
    await act(async () => { h.current().load(); });
    await act(() => h.current().loadMore());
    await h.unmount();
    const back = await mount(fetch, 'ads:1');
    expect(back.seen[0]).toMatchObject({ busy: false, hasNext: true, items: [{ id: 1 }, { id: 2 }, { id: 3 }, { id: 4 }] });
    rows.now = [1, 2, 3, 4];
    await act(async () => { back.current().load(); });
    expect([ids(back), back.current().hasNext, back.current().busy]).toEqual([[1, 2, 3, 4], false, false]);
    expect((await mount(fetch, 'ads:2')).seen[0]).toMatchObject({ busy: true, items: [] });
  });
});

describe('a list: answers that come in the wrong order', () => {
  type Row = { id: number };
  const answer = (ids: number[], next: string | null = null) => ({ count: 9, next, previous: null, results: ids.map((id) => ({ id })) });
  type Page = ReturnType<typeof answer>;
  type Fetch = (page: number) => Promise<Page>;
  const mount = (fetchPage: Fetch, keepAs?: string) => renderHook((f: Fetch) => usePaginatedList<Row>(f, keepAs), fetchPage);
  const ids = (h: { current: () => { items: Row[] } }) => h.current().items.map((r) => r.id);

  it('rows of «show more» asked for before a refresh are dropped', async () => {
    const slow = later<Page>();
    const fetch = vi.fn(async (page: number) => (page === 1 ? answer([1, 2], 'next') : slow.promise));
    const h = await mount(fetch);
    await act(async () => { h.current().load(); });
    let more: Promise<void>;
    await act(async () => { more = h.current().loadMore(); });
    expect(h.current().loadingMore).toBe(true);
    await act(() => h.current().refresh());
    await act(async () => { slow.done(answer([3])); await more; });
    expect([ids(h), h.current().hasNext, h.current().loadingMore]).toEqual([[1, 2], true, false]);
  });
  it('of two refreshes the later one wins', async () => {
    const answers = [Promise.resolve(answer([1]))];
    const h = await mount(vi.fn(() => answers.shift()!));
    await act(async () => { h.current().load(); });
    const [old, fresh] = [later<Page>(), later<Page>()];
    answers.push(old.promise, fresh.promise);
    let both: Promise<unknown>;
    await act(async () => { both = Promise.all([h.current().refresh(), h.current().refresh()]); });
    await act(async () => { fresh.done(answer([2])); });
    await act(async () => { old.done(answer([1])); await both; });
    expect(ids(h)).toEqual([2]);
  });
  it('a late answer does not hide the wait for the newer one', async () => {
    const [old, fresh] = [later<Page>(), later<Page>()];
    const answers = [old.promise, fresh.promise];
    const h = await mount(vi.fn(() => answers.shift()!));
    await act(async () => { h.current().load(); });
    await act(async () => { h.current().load(); });
    await act(async () => { old.done(answer([1])); });
    expect([h.current().busy, ids(h)]).toEqual([true, []]);
    await act(async () => { fresh.done(answer([2])); });
    expect([h.current().busy, ids(h)]).toEqual([false, [2]]);
  });
  it('a refresh reads only the pages that are shown; a new load forgets the old error', async () => {
    const fetch = vi.fn(async (page: number) => answer([page * 2 - 1, page * 2], 'next'));
    const h = await mount(fetch);
    await act(async () => { h.current().load(); });
    fetch.mockClear();
    await act(() => h.current().refresh());
    expect(fetch.mock.calls).toEqual([[1]]);
    fetch.mockRejectedValueOnce(new Error('down'));
    await act(() => h.current().loadMore());
    expect(h.current().moreError).not.toBeNull();
    await act(async () => { h.current().load(); });
    expect(h.current().moreError).toBeNull();
  });
  it('«back» shows the kept rows without a spinner and reads only their pages', async () => {
    const fetch = vi.fn(async (page: number) => answer([page * 2 - 1, page * 2], 'next'));
    const h = await mount(fetch, 'kept');
    await act(async () => { h.current().load(); });
    await h.unmount();
    fetch.mockClear();
    const back = await mount(fetch, 'kept');
    await act(async () => { back.current().load(); });
    expect(fetch.mock.calls).toEqual([[1]]);
    expect(back.seen.map((r) => r.busy)).not.toContain(true);
  });
  it('a page that is only partly new adds only the new rows', async () => {
    const pages = [answer([1, 2], 'next'), answer([1, 2], 'next'), answer([2, 3])];
    const h = await mount(vi.fn(async (page: number) => pages[page - 1]));
    await act(async () => { h.current().load(); });
    await act(() => h.current().loadMore());
    expect(ids(h)).toEqual([1, 2, 3]);
  });
  it('rows of a failed load are not kept for «back»', async () => {
    const h = await mount(vi.fn(async () => { throw new Error('down'); }), 'failed');
    await act(async () => { h.current().load(); });
    await h.unmount();
    expect((await mount(vi.fn(async () => answer([1])), 'failed')).seen[0]).toMatchObject({ busy: true, items: [] });
  });
});

it('a shown phone is counted once, whoever opened it; a refusal is not', async () => {
  document.body.innerHTML = '';
  trackEvent.mockClear();
  let reply: Reply = { status: 429, body: {} };
  mockFetch(() => reply);
  const mount = (guest: boolean) => renderHook(() => usePhoneReveal(5, guest, false), undefined);
  const person = await mount(false);
  await act(() => person.current().reveal());
  expect(trackEvent).not.toHaveBeenCalled();
  reply = { body: { contact_phone: '+380' } };
  await act(() => person.current().reveal());
  expect(trackEvent.mock.calls).toEqual([['phone_reveal', { source: 'listing' }]]);
  const guest = await mount(true);
  await act(() => guest.current().reveal());
  expect(trackEvent).toHaveBeenCalledOnce();
  await act(async () => { guest.current().onGuestPhone('+380'); });
  expect(trackEvent.mock.calls[1]).toEqual(['phone_reveal', { source: 'listing' }]);
});

it('the settings of the check are asked for again with every retry', async () => {
  const fetch = mockFetch(() => ({ status: 500, body: {} }));
  const h = await renderHook(useAuthConfig, undefined);
  for (let i = 0; i < 2; i++) await act(async () => { h.current().retry(); });
  expect(fetch.mock.calls.map(([url]) => url)).toEqual(Array(3).fill('http://localhost:8000/api/v1/auth/config/'));
});
