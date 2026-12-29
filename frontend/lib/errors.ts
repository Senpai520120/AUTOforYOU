/**
 * The single parsing of API errors for the user (task 6.2, 08-Q16).
 * The text of a server exception (5xx) is not shown.
 */
import { ApiError } from '@/api/client';

export { ApiError };

/** A 429 of sign-in, registration and account actions. */
export const TOO_MANY_ATTEMPTS = 'Забагато спроб. Спробуйте пізніше.';

function firstMessage(value: unknown): string | null {
  if (typeof value === 'string') return value.trim() || null;
  if (Array.isArray(value)) {
    for (const v of value) {
      const m = firstMessage(v);
      if (m) return m;
    }
    return null;
  }
  if (value && typeof value === 'object') {
    for (const v of Object.values(value as Record<string, unknown>)) {
      const m = firstMessage(v);
      if (m) return m;
    }
  }
  return null;
}

/** The first message from a 400 body: detail, non_field_errors, then the first field. */
export function firstDataMessage(data: unknown): string | null {
  if (!data || typeof data !== 'object') return firstMessage(data);
  const obj = data as Record<string, unknown>;
  return firstMessage(obj.detail) ?? firstMessage(obj.non_field_errors) ?? firstMessage(obj);
}

export function getErrorMessage(err: unknown): string {
  if (!(err instanceof ApiError)) return "Немає з'єднання з сервером";
  const { status } = err;
  // Status 0: no answer in time, the text is ours (api/client.ts).
  if (status === 0) return err.message;
  if (status === 403 && (err.data as { code?: string } | null)?.code === 'email_not_verified') {
    return 'Підтвердіть email, щоб виконати цю дію. Це можна зробити в кабінеті.';
  }
  if (status === 401 || status === 403) return 'Немає доступу';
  if (status === 404) return 'Не знайдено';
  if (status === 429) return 'Забагато запитів, спробуйте пізніше';
  if (status >= 500) return 'Сервіс тимчасово недоступний';
  return firstDataMessage(err.data) ?? 'Не вдалося виконати запит';
}

/** A 429 of the messenger: the limit of a new account says when to write again, any other one is generic. */
export function tooManyMessagesText(data: unknown): string {
  const limit = data as { code?: string; detail?: string } | null;
  return limit?.code === 'new_account_limit' && limit.detail ? limit.detail : 'Забагато повідомлень, зачекайте';
}
