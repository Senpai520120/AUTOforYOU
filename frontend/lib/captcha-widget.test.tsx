import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Captcha from '@/components/ui/Captcha';
import { mockFetch, type Reply } from './testing/api';
import { act } from './testing/hook';

const CONFIG = { provider: 'honeypot' as const, site_key: '', login_after_failures: 0, on_login: false, form_token: 'spent' };

/** Mounts the widget the way a form does after `responses` answers of the server, then waits out the fill time. */
async function tokensAfter(responses: number, reply: Reply | Promise<Reply>) {
  const fetch = mockFetch(() => reply);
  const tokens: (string | null)[] = [];
  const onToken = (token: string | null) => tokens.push(token);
  const root = createRoot(document.createElement('div'));
  await act(async () => { root.render(<Captcha config={CONFIG} onToken={onToken} resetKey={responses} />); });
  await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  await act(async () => { root.unmount(); });
  return { tokens: tokens.filter((t) => t !== null), requests: fetch.mock.calls.length };
}

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });

describe('the honeypot form token is one-time', () => {
  const fresh = { body: { captcha: { ...CONFIG, form_token: 'fresh' } } };

  it('a new form uses the token of the config', async () => {
    expect(await tokensAfter(0, fresh)).toEqual({ tokens: ['spent'], requests: 0 });
  });
  it('a form reopened after a response takes a new one', async () => {
    expect(await tokensAfter(1, fresh)).toEqual({ tokens: ['fresh'], requests: 1 });
  });
  it('the spent token is never offered while the new one is on the way', async () => {
    expect((await tokensAfter(1, new Promise<Reply>(() => {}))).tokens).toEqual([]);
  });
});
