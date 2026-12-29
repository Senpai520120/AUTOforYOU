'use client';
import { useLayoutEffect, type RefObject } from 'react';

/**
 * The form is on screen before its script. What was typed in that time is in the fields but not in the state,
 * and the next render would wipe it: take it over once, right after hydration.
 */
export function useTypedBeforeLoad(form: RefObject<HTMLFormElement | null>, take: (typed: Record<string, string>) => void) {
  useLayoutEffect(() => {
    const typed: Record<string, string> = {};
    for (const field of Array.from(form.current?.elements ?? [])) {
      if (field instanceof HTMLInputElement && field.name && field.type !== 'checkbox' && field.value) {
        typed[field.name] = field.value;
      }
    }
    if (Object.keys(typed).length) take(typed);
    // Only the first render: afterwards the state owns the fields.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}

/** The same for one field that has no name in the form: taken when it differs from what was rendered. */
export function useFieldTypedBeforeLoad(field: RefObject<HTMLInputElement | null>, rendered: string, take: (typed: string) => void) {
  useLayoutEffect(() => {
    const typed = field.current?.value;
    if (typed && typed !== rendered) take(typed);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}
