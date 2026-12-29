/**
 * Source of the request (Н-26, Н-37): UTM, referrer and entry page.
 *
 * - Only sessionStorage: no cookies and no consent needed (own data, not passed to third parties).
 * - All access to the storage is in try/catch (Safari private mode, storage blocked).
 * - "First touch": the saved value is not overwritten by ordinary navigations; fresh utm_* in the URL
 *   replace the saved utm. The referrer of the site itself is ignored. The URL — only the path, without
 * query.
 * - Only non-empty values go to the API.
 */
const KEY = 'afy:attribution';
const UTM_KEYS = ['source', 'medium', 'campaign', 'content'] as const;
// The same rule as in the backend (leads/validators.py): letters, digits, _ . -, up to 100 characters.
const UTM_VALUE = /^[\p{L}\p{N}_.-]{1,100}$/u;

export interface Attribution {
  utm?: Record<string, string>;
  referrer?: string;
  entry_page_url?: string;
}

function read(): Attribution | null {
  try {
    const raw = window.sessionStorage.getItem(KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? (parsed as Attribution) : null;
  } catch {
    return null;
  }
}

function write(value: Attribution) {
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify(value));
  } catch {
    // storage unavailable — the form works without the source
  }
}

function freshUtm(search: string): Record<string, string> {
  const params = new URLSearchParams(search);
  const utm: Record<string, string> = {};
  for (const key of UTM_KEYS) {
    const v = params.get(`utm_${key}`)?.trim() ?? '';
    if (UTM_VALUE.test(v)) utm[key] = v;
  }
  return utm;
}

function externalReferrer(): string {
  try {
    if (!document.referrer) return '';
    const url = new URL(document.referrer);
    if (url.host === window.location.host) return '';
    return `${url.protocol}//${url.host}`;
  } catch {
    return '';
  }
}

/** Called on each visit to a page; it decides itself what to store. */
export function captureAttribution(): void {
  if (typeof window === 'undefined') return;
  const utm = freshUtm(window.location.search);
  const stored = read();
  if (stored) {
    if (Object.keys(utm).length) write({ ...stored, utm });
    return;
  }
  const record: Attribution = { entry_page_url: window.location.pathname };
  if (Object.keys(utm).length) record.utm = utm;
  const referrer = externalReferrer();
  if (referrer) record.referrer = referrer;
  write(record);
}

export function getAttribution(): Attribution {
  if (typeof window === 'undefined') return {};
  const stored = read();
  if (!stored) return {};
  const result: Attribution = {};
  if (stored.utm && Object.keys(stored.utm).length) result.utm = stored.utm;
  if (stored.referrer) result.referrer = stored.referrer;
  if (stored.entry_page_url) result.entry_page_url = stored.entry_page_url;
  return result;
}
