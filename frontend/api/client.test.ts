import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { mockFetch, type Reply } from '@/lib/testing/api';

const API = 'http://localhost:8000';
const REFRESH = `${API}/api/v1/auth/token/refresh/`;

let client: typeof import('./client');
const events: string[] = [];
const note = (e: Event) => { events.push(e.type); };

const setCookie = (text: string) => { document.cookie = `${text}; path=/`; };
const dropCookies = () => ['csrftoken', 'has_session'].forEach((name) => setCookie(`${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT`));

beforeEach(async () => {
  vi.resetModules();
  client = await import('./client');
  dropCookies();
  events.length = 0;
  for (const name of ['auth:expired', 'auth:refreshed']) window.addEventListener(name, note);
});
afterEach(() => {
  for (const name of ['auth:expired', 'auth:refreshed']) window.removeEventListener(name, note);
  dropCookies();
});

const sent = (mock: ReturnType<typeof mockFetch>, i = 0) => {
  const [url, init] = mock.mock.calls[i];
  return { url: String(url), method: init!.method, headers: Object.fromEntries(new Headers(init!.headers)), body: init!.body, credentials: init!.credentials };
};

describe('what is sent', () => {
  it('reading: with cookies, without a token and a content type', async () => {
    setCookie('csrftoken=abc');
    const fetch = mockFetch(() => ({ body: { ok: 1 } }));
    expect(await client.apiGet('/x/')).toEqual({ ok: 1 });
    expect(sent(fetch)).toEqual({ url: `${API}/x/`, method: 'GET', headers: {}, body: undefined, credentials: 'include' });
  });

  it.each(['apiPost', 'apiPut', 'apiPatch'] as const)('%s: JSON with the CSRF token', async (name) => {
    setCookie('csrftoken=abc');
    const fetch = mockFetch(() => ({ body: {} }));
    await client[name]('/x/', { a: 1 });
    expect(sent(fetch)).toMatchObject({
      method: name.replace('api', '').toUpperCase(), headers: { 'content-type': 'application/json', 'x-csrftoken': 'abc' }, body: '{"a":1}',
    });
  });

  it('deleting and a post without a body have the token but no content type', async () => {
    setCookie('csrftoken=abc');
    const fetch = mockFetch(() => ({ status: 204 }));
    expect(await client.apiDelete('/x/')).toBeUndefined();
    await client.apiPost('/x/');
    expect(sent(fetch, 0)).toMatchObject({ method: 'DELETE', headers: { 'x-csrftoken': 'abc' } });
    expect(sent(fetch, 1)).toEqual({ url: `${API}/x/`, method: 'POST', headers: { 'x-csrftoken': 'abc' }, body: undefined, credentials: 'include' });
  });

  it('extra headers are kept, the given content type is not replaced', async () => {
    setCookie('csrftoken=abc');
    const fetch = mockFetch(() => ({ body: {} }));
    await client.apiPost('/x/', { a: 1 }, { 'Idempotency-Key': 'k', 'Content-Type': 'text/plain' });
    expect(sent(fetch).headers).toEqual({ 'idempotency-key': 'k', 'content-type': 'text/plain', 'x-csrftoken': 'abc' });
  });

  it('a file goes as a form: the browser writes the content type itself', async () => {
    setCookie('csrftoken=abc');
    const fetch = mockFetch(() => ({ body: {} }));
    const form = new FormData();
    await client.apiUpload('/x/', form);
    expect(sent(fetch)).toMatchObject({ method: 'POST', headers: { 'x-csrftoken': 'abc' } });
    expect(sent(fetch).headers).not.toHaveProperty('content-type');
    expect(sent(fetch).body).toBe(form);
  });
});

describe('answers', () => {
  it('an empty body is not a lost connection', async () => {
    mockFetch(() => ({ status: 201 }));
    expect(await client.apiPost('/x/')).toBeUndefined();
  });
  it('a refusal carries the status, the body and the text of the server', async () => {
    mockFetch(() => ({ status: 400, body: { detail: 'Ні' } }));
    await expect(client.apiGet('/x/')).rejects.toMatchObject({ status: 400, data: { detail: 'Ні' }, message: 'Ні' });
    mockFetch(() => ({ status: 502, text: '<html>' }));
    await expect(client.apiGet('/x/')).rejects.toMatchObject({ status: 502, data: {}, message: 'HTTP 502' });
    expect(new client.ApiError(500, null).message).toBe('HTTP 500');
    expect(new client.ApiError(500, { detail: ['a'] }).message).toBe('HTTP 500');
  });
  it('a file comes back as a file, its refusal as an error', async () => {
    mockFetch(() => ({ text: 'a;b' }));
    expect(await (await client.apiBlob('/x/')).text()).toBe('a;b');
    mockFetch(() => ({ status: 403, body: { detail: 'Ні' } }));
    await expect(client.apiBlob('/x/')).rejects.toMatchObject({ status: 403 });
  });
});

describe('an expired session', () => {
  /** The API that refuses until the session is refreshed. */
  function server(refresh: () => Reply) {
    let fresh = false;
    return mockFetch((url) => {
      if (url !== REFRESH) return fresh ? { body: { ok: 1 } } : { status: 401, body: { detail: 'expired' } };
      const reply = refresh();
      if (!(reply instanceof Error) && (reply.status ?? 200) === 200) fresh = true;
      return reply;
    });
  }
  const refreshes = (mock: ReturnType<typeof mockFetch>) => mock.mock.calls.filter(([url]) => url === REFRESH).length;

  it('is refreshed once for all requests of the page, and they are repeated', async () => {
    setCookie('has_session=1');
    setCookie('csrftoken=abc');
    const fetch = server(() => ({ body: {} }));
    expect(await Promise.all([client.apiGet('/a/'), client.apiGet('/b/'), client.apiGet('/c/')])).toEqual([{ ok: 1 }, { ok: 1 }, { ok: 1 }]);
    expect(refreshes(fetch)).toBe(1);
    expect(fetch.mock.calls.find(([url]) => url === REFRESH)![1]).toMatchObject({ method: 'POST' });
    expect(events).toEqual(['auth:refreshed']);
  });

  it('the next expiry is refreshed again', async () => {
    setCookie('has_session=1');
    setCookie('csrftoken=abc');
    let calls = 0;
    const fetch = mockFetch((url) => (url === REFRESH ? { body: {} } : { status: (calls += 1) % 2 ? 401 : 200, body: {} }));
    await client.apiGet('/a/');
    await client.apiGet('/a/');
    expect(refreshes(fetch)).toBe(2);
  });

  it('a request sent before the refresh is only repeated', async () => {
    setCookie('has_session=1');
    setCookie('csrftoken=abc');
    let release = () => {};
    const slow = new Promise<void>((done) => { release = done; });
    let fresh = false;
    const seen: Record<string, number> = {};
    const fetch = mockFetch(async (url) => {
      if (url === REFRESH) { fresh = true; return { body: {} }; }
      seen[url] = (seen[url] ?? 0) + 1;
      if (url.endsWith('/slow/') && seen[url] === 1) { await slow; return { status: 401, body: {} }; }
      return fresh ? { body: { ok: 1 } } : { status: 401, body: {} };
    });
    const late = client.apiGet('/slow/');
    await client.apiGet('/quick/');
    release();
    expect(await late).toEqual({ ok: 1 });
    expect(refreshes(fetch)).toBe(1);
  });

  it('a guest has nothing to refresh', async () => {
    const fetch = server(() => ({ body: {} }));
    await expect(client.apiGet('/a/')).rejects.toMatchObject({ status: 401 });
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(events).toEqual(['auth:expired']);
  });

  it('a refused refresh ends the session after one more try', async () => {
    setCookie('has_session=1');
    setCookie('csrftoken=abc');
    const fetch = server(() => ({ status: 401, body: {} }));
    await expect(client.apiGet('/a/')).rejects.toMatchObject({ status: 401 });
    expect(fetch.mock.calls.map(([url]) => url)).toEqual([`${API}/a/`, REFRESH, `${API}/a/`]);
    expect(events).toEqual(['auth:expired']);
  });

  it('another tab has refreshed already: the repeated request goes through', async () => {
    setCookie('has_session=1');
    setCookie('csrftoken=abc');
    let tries = 0;
    mockFetch((url) => (url === REFRESH ? { status: 401, body: {} } : { status: (tries += 1) === 1 ? 401 : 200, body: { ok: 1 } }));
    expect(await client.apiGet('/a/')).toEqual({ ok: 1 });
    expect(events).toEqual([]);
  });

  it.each([{ status: 429, body: {} }, { status: 500, body: {} }, new Error('down')])('a failure of the refresh itself does not sign out: %j', async (reply) => {
    setCookie('has_session=1');
    setCookie('csrftoken=abc');
    const fetch = server(() => reply);
    await expect(client.apiGet('/a/')).rejects.toMatchObject({ status: 401 });
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(events).toEqual([]);
  });

  it.each(['/api/v1/auth/token/', '/api/v1/auth/token/refresh/', '/api/v1/auth/token/logout/'])('a 401 of %s is the answer itself', async (path) => {
    setCookie('has_session=1');
    setCookie('csrftoken=abc');
    const fetch = mockFetch(() => ({ status: 401, body: {} }));
    await expect(client.apiPost(path, {})).rejects.toMatchObject({ status: 401 });
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(events).toEqual([]);
  });

  it('two tabs take turns through a lock of the browser', async () => {
    setCookie('has_session=1');
    setCookie('csrftoken=abc');
    const request = vi.fn((_name: string, run: () => Promise<unknown>) => run());
    vi.stubGlobal('navigator', { locks: { request } });
    server(() => ({ body: {} }));
    await client.apiGet('/a/');
    expect(request).toHaveBeenCalledExactlyOnceWith('auth-refresh', expect.any(Function));
  });
});

describe('a server that does not answer', () => {
  // The signal is aborted at once, as AbortSignal.timeout does after its time.
  const expired = () => {
    const limits: number[] = [];
    vi.spyOn(AbortSignal, 'timeout').mockImplementation((ms) => {
      limits.push(ms);
      return AbortSignal.abort(new DOMException('late', 'TimeoutError'));
    });
    const fetch = vi.fn(async (_url: string, init: RequestInit) => { throw init.signal!.reason; });
    vi.stubGlobal('fetch', fetch);
    setCookie('csrftoken=abc');
    return { limits, fetch };
  };

  it('a read is given up after 20 s', async () => {
    const { limits } = expired();
    await expect(client.apiGet('/x/')).rejects.toMatchObject({ status: 0, message: expect.stringMatching(/^Сервер не відповів/) });
    expect(limits).toEqual([client.READ_TIMEOUT_MS]);
  });

  it('a write says that the answer did not come and is not repeated', async () => {
    const { limits, fetch } = expired();
    await expect(client.apiPost('/x/', {})).rejects.toMatchObject({ status: 0, message: client.WRITE_TIMEOUT_TEXT });
    expect(limits).toEqual([client.WRITE_TIMEOUT_MS]);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it('an upload gets minutes', async () => {
    const { limits } = expired();
    await expect(client.apiUpload('/x/', new FormData())).rejects.toBeInstanceOf(client.TimeoutError);
    expect(limits).toEqual([client.UPLOAD_TIMEOUT_MS]);
  });

  it('a file gets minutes: its body counts towards the limit', async () => {
    const { limits } = expired();
    await expect(client.apiBlob('/x/')).rejects.toBeInstanceOf(client.TimeoutError);
    expect(limits).toEqual([client.FILE_TIMEOUT_MS]);
  });

  it('a lost connection stays a lost connection', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')));
    await expect(client.apiGet('/x/')).rejects.toBeInstanceOf(TypeError);
  });
});
