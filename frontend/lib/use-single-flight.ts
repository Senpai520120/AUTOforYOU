'use client';
import { useCallback, useRef } from 'react';

/** Runs one action at a time: a double click while the first one waits for the server does nothing. */
export function useSingleFlight() {
  const running = useRef(false);
  return useCallback(async (action: () => unknown) => {
    if (running.current) return;
    running.current = true;
    try {
      await action();
    } finally {
      running.current = false;
    }
  }, []);
}
