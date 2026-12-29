/** The private ad form: server errors by field, and what an edit actually changed. */
import { ApiError, getErrorMessage } from '@/lib/errors';
import { DOORS_LABEL } from '@/lib/labels';
import type { LocalListing } from '@/lib/types';

/**
 * Fields with a place for an error in the form; the rest of the response keys go into the general block with
 * the field name.
 */
const FIELD_LABELS: Record<string, string> = {
  make: 'Марка', model: 'Модель', make_id: 'Марка', model_id: 'Модель', year: 'Рік', mileage_km: 'Пробіг', engine_cc: "Об'єм двигуна",
  import_origin: 'Звідки пригнано', vin: 'VIN', auction_history_url: 'Лот аукціону', doors: DOORS_LABEL,
  plate_number: 'Держномер', engine_power_hp: 'Потужність', was_taxi: 'Таксі', owners_count: 'Кількість власників',
  exchange: 'Обмін', exchange_note: 'Побажання щодо обміну',
  drive_type: 'Привід', color: 'Колір', customs_cleared: 'Розмитнений', accident: 'Після ДТП',
  fuel_type: 'Тип палива', transmission: 'КПП', body_type: 'Тип кузова', condition: 'Стан',
  price: 'Ціна', currency: 'Валюта', price_type: 'Тип ціни', region: 'Область', city: 'Місто',
  description: 'Опис', contact_phone: 'Телефон', agreed_to_rules: 'Правила',
  legal_confirmed: 'Підтвердження',
  images: 'Фото',
};
const INLINE_FIELDS = new Set([
  'make_id', 'model_id', 'year', 'mileage_km', 'engine_cc', 'price', 'region', 'city',
  'description', 'contact_phone', 'agreed_to_rules', 'legal_confirmed',
  'drive_type', 'color', 'customs_cleared', 'accident', 'vin', 'auction_history_url',
  'plate_number', 'engine_power_hp', 'owners_count', 'exchange_note',
]);

function joinMessages(v: unknown): string {
  if (Array.isArray(v)) return v.map(joinMessages).filter(Boolean).join(' ');
  if (v && typeof v === 'object') return Object.values(v as Record<string, unknown>).map(joinMessages).join(' ');
  return v == null ? '' : String(v);
}

/** 10-Q4: any response with an error becomes visible — the field, the general block or the status text. */
export function mapFormErrors(err: unknown): Record<string, string> {
  if (!(err instanceof ApiError)) return { _general: getErrorMessage(err) };
  if (err.status === 429) {
    // 8.5: the server's reason («Забагато нових оголошень…»), a fallback text — if there is none
    const detail = (err.data as { detail?: unknown } | null)?.detail;
    return { _general: typeof detail === 'string' && detail ? detail : 'Забагато спроб. Спробуйте за кілька хвилин' };
  }
  if (err.status >= 500) return { _general: getErrorMessage(err) };
  const data = err.data;
  if (Array.isArray(data) || typeof data === 'string') {
    return { _general: joinMessages(data) || getErrorMessage(err) };
  }
  if (!data || typeof data !== 'object') return { _general: getErrorMessage(err) };
  const mapped: Record<string, string> = {};
  const general: string[] = [];
  for (const [k, v] of Object.entries(data as Record<string, unknown>)) {
    const text = joinMessages(v);
    if (!text) continue;
    if (INLINE_FIELDS.has(k)) mapped[k] = text;
    else if (k === 'detail' || k === 'non_field_errors') general.push(text);
    else general.push(`${FIELD_LABELS[k] ?? k}: ${text}`);
  }
  if (general.length) mapped._general = general.join(' ');
  if (!Object.keys(mapped).length) mapped._general = getErrorMessage(err);
  return mapped;
}

/** Only fields whose value differs from the initial one (the price — as a number). */
export function diffPayload(payload: Record<string, unknown>, initial: Partial<LocalListing>): Record<string, unknown> {
  const init = initial as Record<string, unknown>;
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(payload)) {
    const before = init[k];
    const same = k === 'price'
      ? Number(v) === Number(before)
      : String(v ?? '') === String(before ?? '');
    if (!same) out[k] = v;
  }
  return out;
}
