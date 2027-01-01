import { pluralUk } from './plural';

/** The server runs in UTC and a visitor may be abroad: without a fixed zone the same page shows two different dates. */
const TIME_ZONE = 'Europe/Kyiv';

/** «щойно / N хв тому / N год тому / 12 жовт.» for an ISO date. */
export function timeAgo(iso: string): string {
  const d = new Date(iso);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return 'щойно';
  if (diff < 3600) return `${Math.floor(diff / 60)} хв тому`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} год тому`;
  return d.toLocaleDateString('uk-UA', { day: 'numeric', month: 'short', timeZone: TIME_ZONE });
}

// 10.17: the single money format `uk-UA` — a space as the thousands separator (U+00A0), a comma as the
// decimal sign.
// The currency designation — as adopted in the project: «$10 000» and «10 000 грн». The parser in e2e strips
// any non-digits.
const numberFormats = new Map<string, Intl.NumberFormat>();

/**
 * A number in uk-UA format; `fraction` — the maximum of decimal places (2 by default, extra zeros are not
 * shown).
 */
export function formatNumber(value: number | string, fraction = 2, minimum = 0): string {
  const key = `${fraction}/${minimum}`;
  let nf = numberFormats.get(key);
  if (!nf) {
    nf = new Intl.NumberFormat('uk-UA', { maximumFractionDigits: fraction, minimumFractionDigits: minimum });
    numberFormats.set(key, nf);
  }
  return nf.format(Number(value));
}

/** Money is either whole or has both decimals: never «16 267,7». */
function formatAmount(value: number | string, fraction: number): string {
  const cents = fraction >= 2 && Math.round(Number(value) * 100) % 100 !== 0;
  return formatNumber(value, fraction, cents ? 2 : 0);
}

export function formatUsd(value: number | string, fraction = 2): string {
  return `$${formatAmount(value, fraction)}`;
}

/** Whole dollars for the budget field of the lead form; undefined when there is nothing to prefill. */
export function budgetFrom(total: string): string | undefined {
  const n = Math.round(Number(total));
  return Number.isFinite(n) && n > 0 ? String(n) : undefined;
}

export function formatUah(value: number | string, fraction = 2): string {
  return `${formatAmount(value, fraction)} грн`;
}

export const CURRENCY_SIGNS: Record<string, string> = { UAH: 'грн', USD: '$', EUR: '€' };

/** A payment sum with its currency. */
export function formatMoney(amount: string, currency: string): string {
  if (currency === 'UAH') return formatUah(amount);
  if (currency === 'USD') return formatUsd(amount);
  return `${formatNumber(amount)} ${currency}`;
}

const dateFormat = new Intl.DateTimeFormat('uk-UA', {
  day: '2-digit', month: '2-digit', year: 'numeric', timeZone: TIME_ZONE,
});
const dateLongFormat = new Intl.DateTimeFormat('uk-UA', {
  day: 'numeric', month: 'long', year: 'numeric', timeZone: TIME_ZONE,
});
const dateTimeFormat = new Intl.DateTimeFormat('uk-UA', {
  day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: TIME_ZONE,
});

/** 2026-12-21 → 21.12.2026. No Date object, so a time zone cannot shift the day. */
export function formatIsoDay(iso: string | null | undefined): string {
  if (!iso) return '';
  const [y, m, d] = iso.split('-');
  return y && m && d ? `${d}.${m}.${y}` : iso;
}

/** 21.12.2026 */
export const formatDate = (iso: string) => dateFormat.format(new Date(iso));

/** 21 грудня 2026 р. */
export const formatDateLong = (iso: string) => dateLongFormat.format(new Date(iso));

/** Calendar days in the site time zone between the date and today: «сьогодні», «вчора», «5 днів тому». */
export function daysAgo(iso: string): string {
  const day = (d: Date) => Date.parse(new Intl.DateTimeFormat('en-CA', { timeZone: TIME_ZONE }).format(d));
  const days = Math.max(0, Math.round((day(new Date()) - day(new Date(iso))) / 86_400_000));
  if (days === 0) return 'сьогодні';
  if (days === 1) return 'вчора';
  return `${days} ${pluralUk(days, { one: 'день', few: 'дні', many: 'днів' })} тому`;
}

/** 21.12.2026, 14:05 */
export const formatDateTime = (iso: string) => dateTimeFormat.format(new Date(iso));

/** A duration in words: «45 хв», «3 год 5 хв», «4 дн». */
export function formatDuration(minutes: number): string {
  if (minutes < 60) return `${minutes} хв`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours} год ${minutes % 60} хв`;
  return `${Math.floor(hours / 24)} дн`;
}

/** A value for a datetime-local input, in Kyiv time. */
export function kyivInputValue(date: Date): string {
  // sv-SE writes a date and time as «YYYY-MM-DD HH:MM».
  return new Intl.DateTimeFormat('sv-SE', { dateStyle: 'short', timeStyle: 'short', timeZone: TIME_ZONE })
    .format(date).replace(' ', 'T');
}

/** How the account is called on screen; one made through Telegram may have neither a name nor an email. */
export function accountName(user: { id: number; first_name: string; email: string | null }): string {
  return user.first_name || user.email || `Користувач №${user.id}`;
}
