/** Retrying by itself while the backend restarts: rarer each time, and only while somebody looks at the tab. */
'use client';
import { useEffect, useRef } from 'react';

export const RETRY_DELAYS_MS = [3000, 6000, 12000, 15000];

const JITTER = 0.2;

/** Spread by ±20%, so that the tabs which failed together do not come back together. */
export function retryDelay(attempt: number): number {
  const base = RETRY_DELAYS_MS[Math.min(attempt, RETRY_DELAYS_MS.length - 1)];
  return Math.round(base * (1 - JITTER + Math.random() * 2 * JITTER));
}

/**
 * Calls `run` after each pause until the returned function is called. `minDelayMs` — what the server asked
 * to wait (429); `first` — how many attempts have already been made.
 */
export function startAutoRetry(run: () => unknown, minDelayMs: () => number = () => 0, first = 0): () => void {
  let attempt = first;
  let timer: number | undefined;
  let waiting = false;
  let stopped = false;

  const schedule = () => {
    timer = window.setTimeout(fire, Math.max(retryDelay(attempt), minDelayMs()));
  };
  async function fire() {
    if (document.visibilityState !== 'visible') {
      waiting = true;
      return;
    }
    attempt += 1;
    await run();
    if (!stopped) schedule();
  }
  const onVisible = () => {
    if (!waiting || document.visibilityState !== 'visible') return;
    waiting = false;
    void fire();
  };

  document.addEventListener('visibilitychange', onVisible);
  schedule();
  return () => {
    stopped = true;
    window.clearTimeout(timer);
    document.removeEventListener('visibilitychange', onVisible);
  };
}

export function useAutoRetry(active: boolean, run: () => unknown, minDelayMs = 0, first = 0): void {
  const latest = useRef({ run, minDelayMs, first });
  useEffect(() => {
    latest.current = { run, minDelayMs, first };
  });
  useEffect(() => {
    if (!active) return;
    return startAutoRetry(() => latest.current.run(), () => latest.current.minDelayMs, latest.current.first);
  }, [active]);
}
