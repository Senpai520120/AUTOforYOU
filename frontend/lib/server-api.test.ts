import { beforeEach, describe, expect, it, vi } from 'vitest';
import { mockFetch } from './testing/api';

const cookies = vi.hoisted(() => ({ access: undefined as string | undefined }));
vi.mock('next/headers', () => ({
  cookies: async () => ({ get: (name: string) => (name === 'access' && cookies.access ? { value: cookies.access } : undefined) }),
}));

/** Addresses are read once, when the module loads. */
async function load(internal = 'http://backend:8000/', site = 'https://site.example/') {
  vi.resetModules();
  vi.stubEnv('INTERNAL_API_URL', internal);
  vi.stubEnv('INTERNAL_SSR_KEY', 'ssr-key');
  vi.stubEnv('NEXT_PUBLIC_API_URL', site);
  return import('./server-api');
}
beforeEach(() => { cookies.access = undefined; });

describe('addresses of photos', () => {
  it('the inner address of the server never reaches the browser', async () => {
    const { publicMedia } = await load();
    expect(publicMedia({ a: ['http://backend:8000/media/1.jpg', 'http://backend:8000/media/2.jpg'], b: 'http://backend:8000/api/' }))
      .toEqual({ a: ['https://site.example/media/1.jpg', 'https://site.example/media/2.jpg'], b: 'http://backend:8000/api/' });
  });
  it('anything else comes back as the very same object', async () => {
    const { publicMedia } = await load();
    const data = { photo: 'https://cdn.example/media/1.jpg' };
    expect(publicMedia(data)).toBe(data);
    expect(publicMedia(null)).toBeNull();
    expect(publicMedia(undefined)).toBeUndefined();
    const same = await load('', 'https://site.example');
    const own = { photo: 'https://site.example/media/1.jpg' };
    expect(same.publicMedia(own)).toBe(own);
  });
});

describe('a request of the server', () => {
  it('goes to the inner address with the key and without cookies', async () => {
    const { serverGet } = await load();
    const fetch = mockFetch(() => ({ body: { photo: 'http://backend:8000/media/1.jpg' } }));
    expect(await serverGet('/api/v1/x/', 30)).toEqual({ photo: 'https://site.example/media/1.jpg' });
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe('http://backend:8000/api/v1/x/');
    expect(init).toMatchObject({ headers: { 'X-Internal-SSR-Key': 'ssr-key' }, next: { revalidate: 30 } });
    expect(init!.signal).toBeInstanceOf(AbortSignal);
    await serverGet('/api/v1/x/');
    expect(fetch.mock.calls[1][1]).toMatchObject({ next: { revalidate: 60 } });
  });

  it('serverGet: any failure is null, a zero or false is an answer', async () => {
    const { serverGet } = await load();
    for (const reply of [{ status: 500, body: {} }, { status: 404, body: {} }, new Error('down'), { text: '<html>' }]) {
      mockFetch(() => reply);
      expect(await serverGet('/x/')).toBeNull();
    }
    mockFetch(() => ({ body: 0 }));
    expect(await serverGet('/x/')).toBe(0);
  });

  it('serverFind: only 404 means there is none, an outage throws', async () => {
    const { serverFind, ApiUnavailableError } = await load();
    mockFetch(() => ({ status: 404, body: { detail: 'none' } }));
    expect(await serverFind('/x/')).toBeNull();
    mockFetch(() => ({ body: { id: 1, photo: 'http://backend:8000/media/1.jpg' } }));
    expect(await serverFind('/x/')).toEqual({ id: 1, photo: 'https://site.example/media/1.jpg' });
    for (const reply of [{ status: 500, body: {} }, { status: 403, body: {} }, new Error('down')]) {
      mockFetch(() => reply);
      await expect(serverFind('/x/')).rejects.toBeInstanceOf(ApiUnavailableError);
    }
    expect(new ApiUnavailableError().name).toBe('ApiUnavailableError');
  });

  it('the default time a page may be kept is a minute', async () => {
    const { serverFind } = await load();
    const fetch = mockFetch(() => ({ body: 1 }));
    await serverFind('/x/');
    expect(fetch.mock.calls[0][1]).toMatchObject({ next: { revalidate: 60 } });
  });
});

describe('a request on behalf of the visitor', () => {
  it('passes only the access cookie and is never cached', async () => {
    cookies.access = 'aaa.b-b_b.ccc';
    const { serverGetAuthed } = await load();
    const fetch = mockFetch(() => ({ body: { photo: 'http://backend:8000/media/1.jpg' } }));
    expect(await serverGetAuthed('/api/v1/me/')).toEqual({ photo: 'https://site.example/media/1.jpg' });
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe('http://backend:8000/api/v1/me/');
    expect(init).toMatchObject({ cache: 'no-store', headers: { Cookie: 'access=aaa.b-b_b.ccc', 'X-Internal-SSR-Key': 'ssr-key' } });
  });
  it.each([undefined, 'a; admin=1', 'a\r\nX: 1', ' a', 'a b'])('no request for a guest or a strange cookie: %j', async (value) => {
    cookies.access = value;
    const { serverGetAuthed } = await load();
    const fetch = mockFetch(() => ({ body: 1 }));
    expect(await serverGetAuthed('/x/')).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });
  it('an expired session and a lost connection are null', async () => {
    cookies.access = 'aaa';
    const { serverGetAuthed } = await load();
    mockFetch(() => ({ status: 401, body: { detail: 'expired' } }));
    expect(await serverGetAuthed('/x/')).toBeNull();
    mockFetch(() => new Error('down'));
    expect(await serverGetAuthed('/x/')).toBeNull();
  });
});

describe('pages of a list', () => {
  it.each([['2', 2], ['1', 1], ['0', 1], ['-1', 1], ['1.5', 1], ['abc', 1], ['5x', 1], ['x5', 1], [undefined, 1], ['1234567', 1], ['123456', 123456]])(
    '?page=%s', async (raw, page) => {
      const { pageNumber } = await load();
      expect(pageNumber({ page: raw })).toBe(page);
      expect(pageNumber({ page: raw === undefined ? [] : [raw, '9'] })).toBe(page);
    });

  it.each([
    [1, 1, [1]], [1, 5, [1, 2, 3, null, 5]], [1, 4, [1, 2, 3, 4]], [5, 10, [1, null, 3, 4, 5, 6, 7, null, 10]], [10, 10, [1, null, 8, 9, 10]], [1, 0, []],
  ])('window around %s of %s', async (current, total, shown) => {
    const { pageWindow } = await load();
    expect(pageWindow(current, total)).toEqual(shown);
  });
  it('the window may be narrower', async () => expect((await load()).pageWindow(5, 9, 1)).toEqual([1, null, 4, 5, 6, null, 9]));

  it('only known filters reach the API', async () => {
    const { buildQuery } = await load();
    expect(buildQuery({ make: ['BMW', 'Audi'], page: '', evil: '1', model: undefined }, ['make', 'page', 'model'])).toBe('?make=BMW');
    expect(buildQuery({ evil: '1' }, ['make'])).toBe('');
  });
  it('a link to another page keeps the filters', async () => {
    const { pageHref } = await load();
    expect(pageHref('/ua', { make: ['BMW'], page: '7', color: '', city: undefined }, 3)).toBe('/ua?make=BMW&page=3');
  });
  it('a page beyond the end shows the first one', async () => {
    const { fetchPaginated } = await load();
    const fetch = mockFetch((url) => (url.includes('page=9') ? { status: 404, body: {} } : { body: { results: [1] } }));
    expect(await fetchPaginated('/list/', { page: '9', make: 'BMW' }, ['make', 'page'])).toEqual({ data: { results: [1] }, page: 1 });
    expect(fetch.mock.calls.map(([url]) => url)).toEqual([
      'http://backend:8000/list/?make=BMW&page=9', 'http://backend:8000/list/?make=BMW',
    ]);
    expect(await fetchPaginated('/list/', { page: '2' }, ['page'])).toEqual({ data: { results: [1] }, page: 2 });
  });
  it('the first page is not asked for twice when the API is down', async () => {
    const { fetchPaginated } = await load();
    const fetch = mockFetch(() => new Error('down'));
    expect(await fetchPaginated('/list/', {}, ['page'])).toEqual({ data: null, page: 1 });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
