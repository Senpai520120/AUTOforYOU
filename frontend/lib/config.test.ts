import { beforeEach, describe, expect, it, vi } from 'vitest';

beforeEach(() => {
  vi.resetModules();
  for (const name of ['NEXT_PUBLIC_API_URL', 'NEXT_PUBLIC_SITE_URL', 'NEXT_PHASE', 'INTERNAL_API_URL', 'INTERNAL_SSR_KEY']) vi.stubEnv(name, '');
});

describe('addresses of the site', () => {
  it('come from the settings without a slash at the end', async () => {
    vi.stubEnv('NEXT_PUBLIC_API_URL', ' https://api.example// ');
    vi.stubEnv('NEXT_PUBLIC_SITE_URL', 'https://site.example/');
    expect(await import('./config')).toMatchObject({ API_URL: 'https://api.example', SITE_URL: 'https://site.example' });
    const { absoluteUrl } = await import('./site');
    expect([absoluteUrl('/ua'), absoluteUrl('ua')]).toEqual(['https://site.example/ua', 'https://site.example/ua']);
  });
  it('are local while developing', async () => {
    expect(await import('./config')).toMatchObject({ API_URL: 'http://localhost:8000', SITE_URL: 'http://localhost:3000' });
  });
  it.each([['NEXT_PUBLIC_API_URL', 'NEXT_PUBLIC_SITE_URL'], ['NEXT_PUBLIC_SITE_URL', 'NEXT_PUBLIC_API_URL']])(
    'a build without %s stops and names it', async (missing, given) => {
      vi.stubEnv('NEXT_PHASE', 'phase-production-build');
      vi.stubEnv(given, 'https://site.example');
      await expect(import('./config')).rejects.toThrow(`Не задано ${missing}. Для production-збірки`);
    });
});

describe('the key of the server', () => {
  const headers = async (extra?: Record<string, string>) => (await import('./config.server')).internalHeaders(extra);
  it('is sent only over the inner network', async () => {
    vi.stubEnv('INTERNAL_SSR_KEY', ' key ');
    expect(await headers({ A: '1' })).toEqual({ A: '1' });
    vi.stubEnv('INTERNAL_API_URL', '  ');
    expect(await headers()).toEqual({});
    vi.stubEnv('INTERNAL_API_URL', 'http://backend:8000/');
    expect(await headers({ A: '1' })).toEqual({ A: '1', 'X-Internal-SSR-Key': 'key' });
    vi.stubEnv('INTERNAL_SSR_KEY', '  ');
    expect(await headers()).toEqual({});
  });
  it('without the inner address the public one is used', async () => {
    vi.stubEnv('NEXT_PUBLIC_API_URL', 'https://api.example');
    expect((await import('./config.server')).INTERNAL_API_URL).toBe('https://api.example');
    vi.resetModules();
    vi.stubEnv('INTERNAL_API_URL', ' http://backend:8000// ');
    expect((await import('./config.server')).INTERNAL_API_URL).toBe('http://backend:8000');
  });
});
