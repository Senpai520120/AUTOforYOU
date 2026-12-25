import countries from '@/lib/phone-countries.json';
import { pluralUk } from '@/lib/plural';

/**
 * Phone field: the visitor picks the country and types digits, the site puts the spaces and says at once whether
 * the number fits. The server checks the same rules in `core/phones.py`; its test compares the two tables.
 */
export type PhoneCountry = (typeof countries)[number];

export const PHONE_COUNTRIES: PhoneCountry[] = countries;
export const DEFAULT_COUNTRY: PhoneCountry = countries[0];

export interface PhoneState {
  country: PhoneCountry;
  /** Digits after the country code. With `codeUnknown`: everything typed after the plus. */
  digits: string;
  /** Text started with a plus, but its code is not finished yet or is not in the list. */
  codeUnknown: boolean;
}

/** Any usual spelling: «067…», «380…», «+48 …», «0048 …». A pasted code of another country switches the country. */
export function readPhone(text: string, country: PhoneCountry = DEFAULT_COUNTRY): PhoneState {
  const digits = text.replace(/\D/g, '');
  const withCode = digits.length > country.max && digits.startsWith(country.code)
    && digits.length >= country.code.length + country.min;
  let full: string | null = null;
  if (/^\s*\(?\+/.test(text) || withCode) full = digits;
  else if (digits.startsWith('00')) full = digits.slice(2);
  if (full === null) return { country, digits: withoutTrunkZero(digits, country), codeUnknown: false };

  const found = PHONE_COUNTRIES.find((c) => full.startsWith(c.code));
  if (!found) return { country, digits: full, codeUnknown: true };
  return { country: found, digits: withoutTrunkZero(full.slice(found.code.length), found), codeUnknown: false };
}

/**
 * «067…» is dialled inside Ukraine; after +380 the zero is not needed. In Italy it is a part of the number.
 * A single zero stays until the next digit: it may be the start of «0048…».
 */
function withoutTrunkZero(digits: string, country: PhoneCountry): string {
  if (digits === '0') return digits;
  return country.trunkZero && digits.startsWith('0') ? digits.slice(1) : digits;
}

/** What the API gets: «+380671234567», or an empty string for an empty field. */
export function phoneValue({ country, digits, codeUnknown }: PhoneState): string {
  if (codeUnknown) return `+${digits}`;
  return digits ? `+${country.code}${digits}` : '';
}

/** What the field shows: digits in the groups of the country. */
export function phoneText({ country, digits, codeUnknown }: PhoneState): string {
  if (codeUnknown) return `+${digits}`;
  const parts: string[] = [];
  let rest = digits;
  for (const size of country.groups) {
    if (!rest) break;
    parts.push(rest.slice(0, size));
    rest = rest.slice(size);
  }
  return parts.join(' ') + rest;
}

const digitsCount = (n: number) => `${n} ${pluralUk(n, { one: 'цифру', few: 'цифри', many: 'цифр' })}`;

/** What exactly is wrong and how to fix it. An empty field is left to `required`. */
export function phoneStateError(state: PhoneState): string {
  const { country, digits, codeUnknown } = state;
  if (codeUnknown) return 'Оберіть код країни зі списку зліва.';
  if (!digits) return '';
  if (country.trunkZero && digits.startsWith('0')) return `Після +${country.code} номер не починається з нуля.`;
  if (digits.length < country.min) return `Додайте ще ${digitsCount(country.min - digits.length)}.`;
  if (digits.length > country.max) return `Приберіть зайве: ${digitsCount(digits.length - country.max)}.`;
  return '';
}

export const phoneError = (value: string): string => phoneStateError(readPhone(value));
