'use client';
import { useSyncExternalStore } from 'react';

export interface UnreadCounts {
  messages: number;
  notifications: number;
  /** Fresh requests in the master's feed. */
  feed: number;
}

const NONE: UnreadCounts = { messages: 0, notifications: 0, feed: 0 };

// A store, not a context value, for the same reason as in auth-context: a value that changes above a Suspense
// boundary during hydration duplicates its content. Written only by UnreadCountsPoller, in the browser.
let counts = NONE;
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function publishUnreadCounts(next: UnreadCounts) {
  counts = next;
  listeners.forEach(l => l());
}

export function useUnreadCounts(): UnreadCounts {
  return useSyncExternalStore(subscribe, () => counts, () => NONE);
}
