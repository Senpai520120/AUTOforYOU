'use client';
import { useSyncExternalStore } from 'react';
import { isSidebarCollapsed, rememberSidebar } from '@/lib/cabinet-menu';

// The header, the panel beside the page and the panel under the avatar are separate branches of the layout: a store,
// as in unread-counts, keeps them in step.
/** What the avatar in the header controls. */
export const SIDEBAR_ID = 'cabinet-sidebar';

let hidden = false;
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

const emit = () => listeners.forEach(l => l());

/** `serverValue` is what the server has read from the same cookie: the first paint and the hydration use it. */
export function useSidebarCollapsed(serverValue = false): boolean {
  return useSyncExternalStore(subscribe, isSidebarCollapsed, () => serverValue);
}

export function setSidebarCollapsed(collapsed: boolean) {
  rememberSidebar(collapsed);
  emit();
}

/** Hidden by the avatar on the pages of the cabinet; never remembered. */
export function useSidebarHidden(): boolean {
  return useSyncExternalStore(subscribe, () => hidden, () => false);
}

export function setSidebarHidden(next: boolean) {
  hidden = next;
  emit();
}
