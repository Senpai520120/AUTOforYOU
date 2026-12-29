import { describe, expect, it } from 'vitest';
import { mockFetch } from './testing/api';
import { act, renderHook } from './testing/hook';
import { useCalcOptions } from './use-calc-options';
import type { CalcRatesResponse } from './types';

const rates = (tag: string) => ({ tag }) as unknown as CalcRatesResponse;
const render = (initial: CalcRatesResponse | null) => renderHook(useCalcOptions, initial);
const offline = () => new TypeError('offline');

describe('the calculator reference data', () => {
  it("shows the server's copy at once and then the current one", async () => {
    mockFetch(() => ({ body: rates('current') }));
    const { seen, current } = await render(rates('server'));
    expect(seen[0].data).toEqual(rates('server'));
    expect(current().data).toEqual(rates('current'));
  });

  it("keeps the server's copy when the browser cannot reload it", async () => {
    mockFetch(offline);
    const { current } = await render(rates('server'));
    expect(current()).toMatchObject({ data: rates('server'), failed: false });
  });

  it('with nothing to show reports the failure, and a retry loads the data', async () => {
    let broken = true;
    mockFetch(() => (broken ? offline() : { body: rates('current') }));
    const { current } = await render(null);
    expect(current()).toMatchObject({ data: null, failed: true });
    broken = false;
    await act(async () => current().retry());
    expect(current()).toMatchObject({ data: rates('current'), failed: false, retrying: false });
  });
});
