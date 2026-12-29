/**
 * «Ви переглядали» (9.10): ids of private ads, newest first, kept only in this browser and only after
 * «Прийняти всі» (until a lawyer decides otherwise). The caller checks the consent; lib/consent.ts erases it.
 * Every call survives a blocked or broken storage (private mode): the block is then simply empty.
 */
import { RECENTLY_VIEWED_KEY as KEY } from '@/lib/consent';

export const RECENTLY_VIEWED_LIMIT = 12;

export function readRecentlyViewed(): number[] {
  try {
    const ids: unknown = JSON.parse(window.localStorage.getItem(KEY) ?? '[]');
    if (!Array.isArray(ids)) return [];
    return ids.filter((id): id is number => Number.isInteger(id) && id > 0).slice(0, RECENTLY_VIEWED_LIMIT);
  } catch {
    return [];
  }
}

function write(ids: number[]): void {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(ids.slice(0, RECENTLY_VIEWED_LIMIT)));
  } catch {
    // storage is blocked or full: the history is a convenience, nothing to report
  }
}

export function rememberViewed(id: number): void {
  write([id, ...readRecentlyViewed().filter((other) => other !== id)]);
}

export function forgetViewed(id: number): void {
  write(readRecentlyViewed().filter((other) => other !== id));
}
