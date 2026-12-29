import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { ReactElement, ReactNode } from 'react';
import { mockFetch, type Reply } from './testing/api';

/** The picture itself is made by Next; the test reads what it was asked to draw. */
const drawn = vi.hoisted(() => ({ last: null as unknown }));
vi.mock('next/og', () => ({ ImageResponse: class { constructor(element: unknown) { drawn.last = element; } async arrayBuffer() { return new ArrayBuffer(1); } } }));
vi.mock('node:fs/promises', () => ({ readFile: async () => Buffer.from(''), default: { readFile: async () => Buffer.from('') } }));

const texts = (node: ReactNode): string => {
  if (Array.isArray(node)) return node.map(texts).join('|');
  if (!node || typeof node === 'boolean') return '';
  if (typeof node !== 'object') return String(node);
  const { type, props } = node as ReactElement<{ children?: ReactNode; src?: string }>;
  if (typeof type === 'function') return texts((type as () => ReactNode)());
  return props.src ?? texts(props.children);
};
const API = 'http://localhost:8000';
const ON = { '/api/v1/site-settings/': { body: { c2c_enabled: true } } };
const api = (answers: Record<string, Reply>) => mockFetch((url) => answers[url.replace(API, '')] ?? { status: 404, body: {} });
const headers = (r: Response) => [r.status, r.headers.get('X-OG-Variant'), r.headers.get('Cache-Control'), r.headers.get('Content-Type')];

beforeEach(() => { vi.resetModules(); drawn.last = null; });

describe('cards for social networks', () => {
  it('the card of the site and the card of a car', async () => {
    const { brandCard, itemCard } = await import('./og-card');
    expect(headers(await brandCard())).toEqual([200, 'brand', 'public, max-age=86400, s-maxage=86400', 'image/png']);
    expect(texts(drawn.last as ReactNode)).toContain('Авто з США під ключ');
    expect(headers(await itemCard({ title: 'BMW X5', price: '$1', label: 'Лот' }))).toEqual([200, 'item', 'public, max-age=60, s-maxage=60', 'image/png']);
    for (const text of ['BMW X5', '$1', 'Лот', 'AUTOforYOU']) expect(texts(drawn.last as ReactNode)).toContain(text);
    expect(headers(await itemCard({ title: 'BMW X5', price: '$1', label: 'Лот', photo: 'data:image/png;base64,AA' }))[1]).toBe('photo');
    expect(texts(drawn.last as ReactNode)).toContain('data:image/png;base64,AA');
  });
  it('a longer name is written smaller', async () => {
    const { itemCard } = await import('./og-card');
    const size = async (length: number) => {
      await itemCard({ title: 'x'.repeat(length), price: '', label: '' });
      return Number(/"fontSize":(\d+),"fontWeight":700,"lineHeight":1.1,"maxHeight"/.exec(JSON.stringify(drawn.last))![1]);
    };
    const [s20, s21, s32, s33] = [await size(20), await size(21), await size(32), await size(33)];
    expect([s20 > s21, s21 === s32, s32 > s33]).toEqual([true, true, true]);
  });

  it('the card of a hub', async () => {
    const hub = { make: { name: 'BMW', slug: 'bmw' }, model: null, city: { name: 'Львів' }, price_usd_min: '5000.00' };
    const url = '/api/v1/local/hub/?make=bmw';
    api({ ...ON, [url]: { body: hub } });
    const { hubCard } = await import('./hub-og');
    expect(headers(await hubCard({ make: 'bmw' }))[1]).toBe('item');
    expect(texts(drawn.last as ReactNode).replace(/\u00a0/g, ' ')).toMatch(/BMW, Львів.*орієнтовно від \$5 000/);
    api({ ...ON, [url]: { body: { ...hub, price_usd_min: null } } });
    expect(headers(await hubCard({ make: 'bmw' })).slice(0, 3)).toEqual([200, 'brand', 'public, max-age=60, s-maxage=60']);
    expect(texts(drawn.last as ReactNode)).toContain('BMW, Львів');
    api({ ...ON, [url]: { body: { ...hub, city: null, price_usd_min: null } } });
    await hubCard({ make: 'bmw' });
    expect(texts(drawn.last as ReactNode)).not.toContain('BMW,');
    api({ ...ON, [url]: { status: 500, body: {} } });
    expect(headers(await hubCard({ make: 'bmw' })).slice(0, 3)).toEqual([200, 'brand', 'public, max-age=60, s-maxage=60']);
    api(ON);
    expect((await hubCard({ make: 'bmw' })).status).toBe(404);
    api({ [url]: { body: hub } });
    expect((await hubCard({ make: 'bmw' })).status).toBe(404);
  });
});

describe('the photo of a card', () => {
  const PHOTO = '/media/local_listings/1.jpg';
  const answer = (type: string | null, body = 'abc', init: ResponseInit = {}, length?: number) => {
    const fetch = vi.fn(async () => {
      const r = new Response(body, init);
      if (type) r.headers.set('content-type', type); else r.headers.delete('content-type');
      if (length !== undefined) r.headers.set('content-length', String(length));
      return r;
    });
    vi.stubGlobal('fetch', fetch);
    return fetch;
  };
  const load = async (url: string | null | undefined) => (await import('./og-card')).loadMediaPhoto(url);

  it('is read from the inner server, whatever host the address names', async () => {
    vi.stubEnv('INTERNAL_MEDIA_URL', undefined);
    const fetch = answer('image/jpeg; charset=x');
    expect(await load(`https://evil.example${PHOTO}?x=1`)).toBe(`data:image/jpeg;base64,${Buffer.from('abc').toString('base64')}`);
    expect(fetch).toHaveBeenCalledExactlyOnceWith(`http://nginx${PHOTO}`, { redirect: 'error', signal: expect.any(AbortSignal), next: { revalidate: 60 } });
    answer('image/png');
    expect(await load(PHOTO)).toMatch(/^data:image\/png;base64,/);
  });
  it.each([null, undefined, '', '/media/tracking/1.jpg', '/x/media/local_listings/1.jpg', '/media/local_listings/../tracking/1.jpg', '/media/local_listings/a..b.jpg', 'http://['])('no request for %s', async (url) => {
    const fetch = answer('image/jpeg');
    expect(await load(url)).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });
  it('anything but a small picture is refused', async () => {
    const MAX = 4 * 1024 * 1024;
    for (const make of [() => answer('image/svg+xml'), () => answer(null), () => answer('image/jpeg', 'abc', { status: 404 }), () => answer('image/jpeg', ''), () => answer('image/jpeg', 'abc', {}, MAX + 1), () => answer('image/jpeg', 'x'.repeat(MAX + 1))]) {
      make();
      expect(await load(PHOTO)).toBeNull();
    }
    answer('image/jpeg', 'x'.repeat(MAX), {}, MAX);
    expect(await load(PHOTO)).not.toBeNull();
    vi.stubGlobal('fetch', async () => { throw new Error('down'); });
    expect(await load(PHOTO)).toBeNull();
  });
});

it('data for a card: there is none, or the API is down', async () => {
  const { fetchPublicJson } = await import('./og-card');
  const fetch = api({ '/x/': { body: { a: 1 } }, '/bad/': { status: 500, body: {} }, '/down/': new Error('down') });
  expect(await fetchPublicJson('/x/')).toEqual({ kind: 'ok', data: { a: 1 } });
  expect(fetch.mock.calls[0][1]).toMatchObject({ headers: {}, next: { revalidate: 60 } });
  expect([await fetchPublicJson('/none/'), await fetchPublicJson('/bad/'), await fetchPublicJson('/down/')]).toEqual([{ kind: 'missing' }, { kind: 'error' }, { kind: 'error' }]);
});
