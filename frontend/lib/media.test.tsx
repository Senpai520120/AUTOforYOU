import { renderToString } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const SITE = 'https://autoforyou.example';

/** The modules read the API address when they are loaded. */
async function load(apiUrl: string) {
  vi.stubEnv('NEXT_PUBLIC_API_URL', apiUrl);
  const { mediaSrc } = await import('./media');
  const { default: MediaImage } = await import('@/components/ui/MediaImage');
  const rendered = (src: string, unoptimized?: boolean) => {
    const box = document.createElement('div');
    box.innerHTML = renderToString(<MediaImage src={src} alt="" width={64} height={64} unoptimized={unoptimized} />);
    return box.querySelector('img')!.getAttribute('src');
  };
  return { mediaSrc, rendered };
}

beforeEach(() => vi.resetModules());

describe('mediaSrc', () => {
  it.each([
    [`${SITE}/media/local_listings/1.jpg`, '/media/local_listings/1.jpg'],
    [`${SITE}/media/%D1%84.jpg`, '/media/%D1%84.jpg'],
    [`${SITE}/media/1.jpg?v=2`, `${SITE}/media/1.jpg?v=2`],
    [`${SITE}/images/1.jpg`, `${SITE}/images/1.jpg`],
    ['https://cdn.example/media/1.jpg', 'https://cdn.example/media/1.jpg'],
    ['http://autoforyou.example/media/1.jpg', 'http://autoforyou.example/media/1.jpg'],
    ['/media/1.jpg', '/media/1.jpg'],
    ['/placeholder.svg', '/placeholder.svg'],
    ['blob:https://autoforyou.example/1', 'blob:https://autoforyou.example/1'],
    ['data:image/svg+xml,x', 'data:image/svg+xml,x'],
    ['', ''],
  ])('%s', async (src, expected) => {
    const { mediaSrc } = await load(SITE);
    expect(mediaSrc(src)).toBe(expected);
  });

  it('leaves the address of a local API alone: the browser needs its port', async () => {
    const { mediaSrc } = await load('http://localhost:8000');
    expect(mediaSrc('http://localhost:8000/media/1.jpg')).toBe('http://localhost:8000/media/1.jpg');
  });
});

describe('MediaImage', () => {
  it('a photo of the live site is optimized by its relative path', async () => {
    const { rendered } = await load(SITE);
    expect(rendered(`${SITE}/media/1.jpg`)).toMatch(/^\/_next\/image\?url=%2Fmedia%2F1\.jpg&/);
  });

  it('a photo of localhost goes past the optimizer', async () => {
    const { rendered } = await load('http://localhost');
    expect(rendered('http://localhost/media/1.jpg')).toBe('http://localhost/media/1.jpg');
  });

  it('a photo of another host keeps its address', async () => {
    const { rendered } = await load(SITE);
    expect(rendered('https://cdn.example/media/1.jpg')).toMatch(/^\/_next\/image\?url=https%3A%2F%2Fcdn\.example/);
  });

  it('the caller can still switch the optimizer off', async () => {
    const { rendered } = await load(SITE);
    expect(rendered(`${SITE}/media/1.jpg`, true)).toBe('/media/1.jpg');
  });
});
