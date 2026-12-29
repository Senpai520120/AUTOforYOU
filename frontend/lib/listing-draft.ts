/**
 * Draft of a new ad (9.12): the unfinished form, kept only in this browser and only after «Прийняти всі»
 * (a convenience, not strictly necessary: the form works without it). One key per account; lib/consent.ts
 * erases it. Every call survives a blocked or broken storage (private mode): then there is simply no draft.
 */
import { LISTING_DRAFT_PREFIX, hasAnalyticsConsent } from './consent';
import { hasSessionHint } from './session-hint';
import type { LocalListing } from './types';

/** An abandoned draft is not kept for good; the same term as the Telegram bot draft. */
const DRAFT_DAYS = 7;

/** Typed or answered by the seller; the other fields have a preselected value and say nothing alone. */
const TYPED_FIELDS = [
  'make', 'model', 'year', 'mileage_km', 'engine_cc', 'price', 'city', 'description', 'vin',
  'auction_history_url', 'import_origin', 'doors', 'drive_type', 'color', 'customs_cleared', 'accident',
  'plate_number', 'engine_power_hp', 'owners_count', 'was_taxi', 'exchange', 'exchange_note',
] as const;

export interface ListingDraft {
  savedAt: number;
  fields: Partial<LocalListing>;
}

const keyOf = (userId: number) => `${LISTING_DRAFT_PREFIX}${userId}`;

export function clearListingDraft(userId: number): void {
  try {
    window.localStorage.removeItem(keyOf(userId));
  } catch {
    // storage is blocked: nothing could have been kept
  }
}

/** The stored value, or null when it is broken or older than DRAFT_DAYS. */
function parseDraft(raw: string | null): ListingDraft | null {
  try {
    const draft = JSON.parse(raw ?? 'null') as ListingDraft | null;
    return draft?.fields && Date.now() - draft.savedAt < DRAFT_DAYS * 86_400_000 ? draft : null;
  } catch {
    return null;
  }
}

export function readListingDraft(userId: number): ListingDraft | null {
  if (!hasAnalyticsConsent()) return null;
  try {
    return parseDraft(window.localStorage.getItem(keyOf(userId)));
  } catch {
    return null; // storage is blocked
  }
}

/**
 * Erases outdated and broken drafts of every account. Runs on any page and for guests too: the author of a draft
 * may never come back to the form, and /cookies promises that it is gone after DRAFT_DAYS.
 */
export function purgeOldListingDrafts(): void {
  try {
    Object.keys(window.localStorage)
      .filter((key) => key.startsWith(LISTING_DRAFT_PREFIX) && !parseDraft(window.localStorage.getItem(key)))
      .forEach((key) => window.localStorage.removeItem(key));
  } catch {
    // storage is blocked: nothing could have been kept
  }
}

/** An empty form removes the draft. Nothing is written after a logout made in another tab. */
export function saveListingDraft(userId: number, fields: Partial<LocalListing>): void {
  if (!hasAnalyticsConsent() || !hasSessionHint()) return;
  if (!TYPED_FIELDS.some((name) => fields[name] !== undefined && fields[name] !== '')) {
    clearListingDraft(userId);
    return;
  }
  try {
    window.localStorage.setItem(keyOf(userId), JSON.stringify({ savedAt: Date.now(), fields }));
  } catch {
    // storage is blocked or full: the draft is a convenience, nothing to report
  }
}
