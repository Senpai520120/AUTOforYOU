import type { MouseEvent } from 'react';
import { ApiError } from '@/api/client';
import { apiErrorText } from '@/lib/captcha';

/**
 * Splits a DRF 400 response by form fields (10.28): errors with `fields` keys are returned
 * separately (shown next to the field), the rest (captcha, detail, non_field_errors) — as one text.
 */
export function splitFieldErrors(
  err: unknown,
  fields: readonly string[],
  fallback: string,
): { fieldErrors: Record<string, string>; general: string } {
  const fieldErrors: Record<string, string> = {};
  if (!(err instanceof ApiError) || !err.data || typeof err.data !== 'object') {
    return { fieldErrors, general: apiErrorText(err, fallback) };
  }
  const rest: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(err.data as Record<string, unknown>)) {
    const text = Array.isArray(value) ? value.map(String).join('. ') : typeof value === 'string' ? value : '';
    if (fields.includes(key) && text) fieldErrors[key] = text;
    else rest[key] = value;
  }
  if (!Object.keys(fieldErrors).length) return { fieldErrors, general: apiErrorText(err, fallback) };
  const restText = apiErrorText(new ApiError(err.status, rest), '');
  return { fieldErrors, general: restText };
}

/**
 * onMouseDown of a submit button in a form that checks a field on blur. Without it the press takes the focus away,
 * the error appears above the button and moves it from under the pointer, so the click never happens.
 */
export const keepFieldFocus = (e: MouseEvent) => e.preventDefault();

/**
 * Focus on the first field with aria-invalid="true" inside the form (the LeadForm approach, 10.12). Without
 * such a field — on the
 * message of the whole form, marked with `data-form-error` and `tabIndex={-1}`: in a long form it may be off
 * the screen.
 */
export function focusFirstInvalid(form: HTMLFormElement | null) {
  const el = form?.querySelector<HTMLElement>('[aria-invalid="true"]')
    ?? form?.querySelector<HTMLElement>('[data-form-error]');
  if (!el) return;
  el.scrollIntoView({ block: 'center' });
  el.focus({ preventScroll: true });
}
