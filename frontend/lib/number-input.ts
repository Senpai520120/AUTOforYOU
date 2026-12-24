import { formatNumber } from '@/lib/format';

/**
 * Numbers a person types (10.33): «12 500» and «1,6» are as good as «12500» and «1.6».
 * Fields show the typed text; the API gets the same format as `<input type="number">` used to send.
 */
export interface NumberRules {
  /** Whole numbers only (km, cm³, hryvnias of a service price). */
  integer?: boolean;
  min?: number;
  max?: number;
}

const NUMBER = /^-?\d+(\.\d+)?$/;

/** «12 500,5» → «12500.5». What is not a number comes back as typed, so the validators still reject it. */
export function normalizeNumber(text: string): string {
  const cleaned = text.replace(/\s/g, '').replace(',', '.');
  return NUMBER.test(cleaned) ? cleaned : text.trim();
}

/** A decimal of the API as a person would type it: «600.00» → «600». */
export function editableNumber(value: string | number | null | undefined): string {
  return String(value ?? '').replace(/\.0+$/, '');
}

/** Why the text is not a number of the needed kind; empty text is left to `required`. */
export function numberFormatError(text: string, integer = false): string {
  const value = normalizeNumber(text);
  if (!value) return '';
  if (!NUMBER.test(value)) return 'Вкажіть число цифрами, наприклад 12 500.';
  const decimals = value.split('.')[1]?.length ?? 0;
  if (integer && decimals) return 'Вкажіть ціле число без коми, тисячі можна відділяти пробілом.';
  if (decimals > 2) return 'Після коми не більше двох цифр, тисячі відділяйте пробілом.';
  return '';
}

export function numberError(text: string, { integer, min, max }: NumberRules): string {
  const format = numberFormatError(text, integer);
  const value = normalizeNumber(text);
  if (format || !value) return format;
  if (min !== undefined && Number(value) < min) return `Значення не може бути меншим за ${formatNumber(min)}.`;
  if (max !== undefined && Number(value) > max) return `Значення не може бути більшим за ${formatNumber(max)}.`;
  return '';
}
