'use client';
import { useCallback, useState, type FocusEvent } from 'react';

/** Mirrors Django MinimumLengthValidator default (core/settings.py AUTH_PASSWORD_VALIDATORS). */
export const PASSWORD_MIN_LENGTH = 8;

/**
 * Concrete message for a native constraint failure (10.36 item 1/16): say what is wrong
 * and how to fix it, instead of a generic "invalid value".
 */
export function validityMessage(el: HTMLInputElement): string {
  const v = el.validity;
  if (v.valid) return '';
  if (v.valueMissing) return 'Заповніть це поле';
  if (v.customError) return el.validationMessage;
  if (v.typeMismatch && el.type === 'email') {
    if (!el.value.includes('@')) return 'Не вистачає @ в адресі';
    return 'Перевірте адресу: має бути вигляд name@example.com';
  }
  if (v.tooShort) return `Мінімум ${el.minLength} символів (зараз ${el.value.length})`;
  if (v.patternMismatch) return el.title || 'Перевірте формат';
  return 'Перевірте значення';
}

/**
 * "Reward early, punish late": an error appears only after the field loses focus,
 * and disappears on the first keystroke that makes the value valid (no second blur needed).
 * Fields are keyed by their `name` attribute.
 */
export function useFieldValidation() {
  const [errors, setErrors] = useState<Record<string, string>>({});

  const onBlur = useCallback((e: FocusEvent<HTMLInputElement>) => {
    const el = e.currentTarget;
    // An empty untouched field is not an error until submit.
    if (!el.value && !errors[el.name]) return;
    const msg = validityMessage(el);
    setErrors((prev) => (prev[el.name] === msg ? prev : { ...prev, [el.name]: msg }));
  }, [errors]);

  /** Call from onChange after the value is set: clears an error as soon as the value is valid. */
  const recheck = useCallback((el: HTMLInputElement) => {
    setErrors((prev) => {
      if (!prev[el.name]) return prev;
      const msg = validityMessage(el);
      // While the field is focused only clear, never introduce a new message mid-typing.
      if (msg) return prev;
      return { ...prev, [el.name]: '' };
    });
  }, []);

  return { errors, setErrors, onBlur, recheck };
}
