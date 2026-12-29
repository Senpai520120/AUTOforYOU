import { apiPost, ApiError } from '@/api/client';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

/** 403 with the code email_not_verified: the action requires a confirmed email (task 1.6). */
export function isEmailNotVerified(err: unknown): boolean {
  return err instanceof ApiError && err.status === 403
    && (err.data as { code?: string } | null)?.code === 'email_not_verified';
}

/**
 * The text of the error of a repeated sending of the letter. 503 — mail is not configured (task 3.4a): we
 * show the `detail`
 * from the response («Відправка листів тимчасово не налаштована…»), not the general error.
 */
export function resendErrorText(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 429) return TOO_MANY_ATTEMPTS;
    const detail = (err.data as { detail?: unknown } | null)?.detail;
    if (err.status === 503 && typeof detail === 'string' && detail) return detail;
  }
  return 'Не вдалося надіслати лист. Спробуйте пізніше.';
}

export function resendVerificationEmail() {
  return apiPost<unknown>('/api/v1/auth/verify-email/resend/');
}
