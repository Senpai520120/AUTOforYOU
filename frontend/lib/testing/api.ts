import { vi } from 'vitest';

export type Reply = { status?: number; body?: unknown; text?: string } | Error;

/**
 * Replaces fetch. `answer` gets the address and the options of every request; an Error is a lost connection.
 * Returns the mock, so a test can also look at what was sent.
 */
export function mockFetch(answer: (url: string, init: RequestInit) => Reply | Promise<Reply>) {
  const mock = vi.fn(async (url: string | URL | Request, init: RequestInit = {}) => {
    const reply = await answer(String(url), init);
    if (reply instanceof Error) throw reply;
    const text = reply.text ?? (reply.body === undefined ? '' : JSON.stringify(reply.body));
    const status = reply.status ?? 200;
    return new Response(status === 204 ? null : text, { status });
  });
  vi.stubGlobal('fetch', mock);
  return mock;
}
