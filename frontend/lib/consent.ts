/**
 * Consent to the use of browser storage.
 *
 * The sign-in lives in the httpOnly cookies access/refresh and the csrftoken cookie (task 1.4) —
 * they are strictly necessary, no consent is needed. The choice itself is stored in localStorage.
 * For ePrivacy/GDPR and the Ukrainian law «Про захист персональних даних», cookies and localStorage
 * are equivalent: consent is needed for everything that is not strictly necessary for the service to work.
 *
 * Trackers physically cannot start without the user's consent:
 * the only permitted launch point is hasAnalyticsConsent().
 */

export type ConsentLevel = 'necessary' | 'all';

/** The saved choice. An old string value is read as { level, version: null, ts: null }. */
export interface StoredConsent {
  level: ConsentLevel;
  version: string | null;
  ts: string | null;
}

const STORAGE_KEY = 'cookie_consent';
const CHANGE_EVENT = 'consent:change';
const OPEN_EVENT = 'consent:open';
/**
 * Optional data kept only with «Прийняти всі» (lib/recently-viewed.ts). No imports here: consent.spec runs
 * this file alone.
 */
export const RECENTLY_VIEWED_KEY = 'recently_viewed_listings';
/** An unfinished ad form (lib/listing-draft.ts): one key per account, kept only with «Прийняти всі». */
export const LISTING_DRAFT_PREFIX = 'listing_draft:';

// The current version of the documents: the banner registers it after receiving the public settings.
// So setConsent(level) without a second argument (CookieSettings) also writes the version.
let currentVersion = '';
let currentReconsentRequired = false;

export function registerLegalVersion(version: string | null | undefined, reconsentRequired = false): void {
  const next = version ?? '';
  const changed = next !== currentVersion || reconsentRequired !== currentReconsentRequired;
  currentVersion = next;
  currentReconsentRequired = reconsentRequired;
  // hasAnalyticsConsent() depends on the version: the subscribers (the analytics loader) must recompute the
  // state.
  if (changed && typeof window !== 'undefined') window.dispatchEvent(new Event(CHANGE_EVENT));
}

// localStorage throws an exception in private mode and when storage is disabled.
// The inability to save the choice must not break the page.
function safeRead(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

function safeWrite(value: string | null): void {
  try {
    if (value === null) {
      window.localStorage.removeItem(STORAGE_KEY);
    } else {
      window.localStorage.setItem(STORAGE_KEY, value);
    }
  } catch {
    return;
  }
}

export function clearRecentlyViewed(): void {
  try {
    window.localStorage.removeItem(RECENTLY_VIEWED_KEY);
  } catch {
    // storage is blocked: nothing could have been kept
  }
}

/** Erases the drafts of all accounts, or of all but `keepUserId`: another person may use this browser. */
export function clearListingDrafts(keepUserId?: number): void {
  try {
    const keep = `${LISTING_DRAFT_PREFIX}${keepUserId}`;
    Object.keys(window.localStorage)
      .filter((key) => key.startsWith(LISTING_DRAFT_PREFIX) && key !== keep)
      .forEach((key) => window.localStorage.removeItem(key));
  } catch {
    // storage is blocked: nothing could have been kept
  }
}

const isLevel = (v: unknown): v is ConsentLevel => v === 'all' || v === 'necessary';

/** Safe parsing of the raw value; a damaged value → null (as on the first visit). */
export function parseConsent(raw: string | null): StoredConsent | null {
  if (raw === null) return null;
  if (isLevel(raw)) return { level: raw, version: null, ts: null };
  try {
    const obj: unknown = JSON.parse(raw);
    if (obj && typeof obj === 'object' && isLevel((obj as { level?: unknown }).level)) {
      const o = obj as { level: ConsentLevel; version?: unknown; ts?: unknown };
      return {
        level: o.level,
        version: typeof o.version === 'string' ? o.version : null,
        ts: typeof o.ts === 'string' ? o.ts : null,
      };
    }
  } catch {
    return null;
  }
  return null;
}

/**
 * Runs inline in the server HTML, before the banner is painted: CSS keeps the not yet hydrated banner hidden
 * until this marks <html>. So the banner is in the first paint, yet never blinks for a visitor who has chosen
 * and never appears without JavaScript. Must agree with parseConsent; an exception (broken JSON, no choice,
 * blocked storage) means "ask".
 */
export const COOKIE_ASK_SCRIPT = `(function(){try{var r=window.localStorage.getItem('${STORAGE_KEY}');if(r==='all'||r==='necessary')return;var l=JSON.parse(r).level;if(l==='all'||l==='necessary')return}catch(e){}document.documentElement.setAttribute('data-cookie-ask','')})()`;

/** The raw string from the storage (a primitive: a stable snapshot for useSyncExternalStore). */
export function getRawConsent(): string | null {
  if (typeof window === 'undefined') return null;
  return safeRead();
}

export function readConsent(): StoredConsent | null {
  return parseConsent(getRawConsent());
}

/** The current choice of the user. null — no choice has been made yet. */
export function getConsent(): ConsentLevel | null {
  return readConsent()?.level ?? null;
}

export function setConsent(level: ConsentLevel, version: string | null = currentVersion || null): void {
  if (typeof window === 'undefined') return;
  const value: StoredConsent = { level, version, ts: new Date().toISOString() };
  safeWrite(JSON.stringify(value));
  if (level !== 'all') {
    clearRecentlyViewed();
    clearListingDrafts();
  }
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

/**
 * Whether to ask again: only if the version changed AND the admin requires re-consent.
 * An empty current version (not set by the owner) never causes a repeated request.
 */
export function shouldAskAgain(
  storedVersion: string | null,
  currentVersion: string | null | undefined,
  reconsentRequired: boolean,
): boolean {
  return reconsentRequired && !!currentVersion && storedVersion !== currentVersion;
}

/** Open the cookie choice panel from any page (a button in the footer). */
export function openConsentSettings(): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new Event(OPEN_EVENT));
}

export function subscribeConsentOpen(onOpen: () => void): () => void {
  if (typeof window === 'undefined') return () => {};
  window.addEventListener(OPEN_EVENT, onOpen);
  return () => window.removeEventListener(OPEN_EVENT, onOpen);
}

/** Withdrawal of consent — a requirement of article 11 of the Law «Про захист персональних даних». */
export function clearConsent(): void {
  if (typeof window === 'undefined') return;
  safeWrite(null);
  clearRecentlyViewed();
  clearListingDrafts();
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

/**
 * The single point through which analytics and any trackers are allowed to start.
 * It always returns false until the user has chosen «Прийняти всі».
 */
export function hasAnalyticsConsent(): boolean {
  const stored = readConsent();
  if (stored?.level !== 'all') return false;
  // If by the version of the documents it is necessary to ask again, the former «all» no longer applies.
  return !shouldAskAgain(stored.version, currentVersion, currentReconsentRequired);
}

/** Subscription for useSyncExternalStore. Catches the change both in this tab and in neighbouring ones. */
export function subscribeConsent(onChange: () => void): () => void {
  if (typeof window === 'undefined') return () => {};
  window.addEventListener(CHANGE_EVENT, onChange);
  window.addEventListener('storage', onChange);
  return () => {
    window.removeEventListener(CHANGE_EVENT, onChange);
    window.removeEventListener('storage', onChange);
  };
}
