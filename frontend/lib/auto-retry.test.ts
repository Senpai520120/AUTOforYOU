import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { startAutoRetry } from './auto-retry';

const tabIs = (state: DocumentVisibilityState) => {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state);
  document.dispatchEvent(new Event('visibilitychange'));
};
const pass = (ms: number) => vi.advanceTimersByTimeAsync(ms);

describe('retrying by itself', () => {
  const run = vi.fn();
  let stop = () => {};
  beforeEach(() => {
    vi.useFakeTimers();
    vi.spyOn(Math, 'random').mockReturnValue(0.5); // no jitter
    run.mockReset();
    tabIs('visible');
  });
  afterEach(() => { stop(); vi.useRealTimers(); });

  it('waits 3, 6, 12 and then 15 seconds', async () => {
    stop = startAutoRetry(run);
    for (const [index, seconds] of [3, 6, 12, 15, 15].entries()) {
      await pass(seconds * 1000 - 1);
      expect(run).toHaveBeenCalledTimes(index);
      await pass(1);
      expect(run).toHaveBeenCalledTimes(index + 1);
    }
  });

  it.each([[0, 2400], [1, 3600]])('spreads the pause by 20%% (random %s)', async (random, ms) => {
    vi.mocked(Math.random).mockReturnValue(random);
    stop = startAutoRetry(run);
    await pass(ms - 1);
    expect(run).not.toHaveBeenCalled();
    await pass(1);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('waits as long as the server asks', async () => {
    stop = startAutoRetry(run, () => 40_000);
    await pass(39_999);
    expect(run).not.toHaveBeenCalled();
    await pass(1);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('does nothing in a hidden tab and goes on when it is looked at', async () => {
    stop = startAutoRetry(run);
    tabIs('hidden');
    await pass(60_000);
    expect(run).not.toHaveBeenCalled();
    tabIs('visible');
    await pass(0);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('stops when told to', async () => {
    stop = startAutoRetry(run);
    await pass(3000);
    stop();
    await pass(60_000);
    expect(run).toHaveBeenCalledTimes(1);
  });
});
