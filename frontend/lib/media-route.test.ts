// @vitest-environment node
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { GET } from '@/app/media/[...path]/route';

const fetchMock = vi.fn<typeof fetch>();
const get = (path: string) => GET(new Request(`http://frontend:3000${path}`));
const answer = (status: number, headers: Record<string, string>) =>
  fetchMock.mockResolvedValue(new Response('bytes', { status, headers }));

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  vi.stubEnv('INTERNAL_MEDIA_URL', 'http://media.internal');
});

describe('GET /media/ for the optimizer', () => {
  it('passes the photo and its headers from the internal address', async () => {
    const passed = {
      'content-type': 'image/jpeg', 'content-length': '5', 'cache-control': 'max-age=604800',
      etag: '"abc"', 'last-modified': 'Fri, 01 Jan 2027 00:00:00 GMT',
    };
    answer(200, { ...passed, 'set-cookie': 'a=1' });
    const res = await get('/media/local_listings/%D1%84%20(1).jpg');
    expect(res.status).toBe(200);
    expect(Object.fromEntries(res.headers)).toEqual({ ...passed, 'x-content-type-options': 'nosniff' });
    expect(await res.text()).toBe('bytes');
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('http://media.internal/media/local_listings/%D1%84%20(1).jpg');
    expect(init?.redirect).toBe('error');
    expect(init?.signal).toBeInstanceOf(AbortSignal);
  });

  it.each(['/media/a%2F..%2Fb.jpg', '/media/a%5Cb.jpg', '/media/a//b.jpg', '/media/', '/media/%E0%A4%A.jpg', '/media/%2e%2e/private/a.jpg'])(
    'refuses %s without asking anyone', async (path) => {
      answer(200, { 'content-type': 'image/jpeg' });
      expect((await get(path)).status).toBe(404);
      expect(fetchMock).not.toHaveBeenCalled();
    });

  it.each(['text/html', 'image/svg+xml'])('does not pass %s', async (type) => {
    answer(200, { 'content-type': type });
    expect((await get('/media/1.jpg')).status).toBe(404);
  });

  it.each([[404, 404], [500, 502], [403, 502]])('upstream %i becomes %i', async (upstream, status) => {
    answer(upstream, { 'content-type': 'image/jpeg' });
    expect((await get('/media/1.jpg')).status).toBe(status);
  });

  it('a network failure or a timeout is 502', async () => {
    fetchMock.mockRejectedValue(new TypeError('fetch failed'));
    expect((await get('/media/1.jpg')).status).toBe(502);
  });
});
