'use client';
import { useId, useLayoutEffect, useRef, useState, type ComponentProps } from 'react';
import { Input } from '@/components/shadcn/input';
import FieldError from '@/components/ui/FieldError';
import { normalizeNumber, numberError, type NumberRules } from '@/lib/number-input';
import { useHydrated } from '@/lib/use-hydrated';

type Props = Omit<ComponentProps<'input'>, 'type' | 'inputMode' | 'value' | 'defaultValue' | 'onChange' | 'min' | 'max' | 'step' | 'ref'>
  & NumberRules & {
    /** Normalized number (see `normalizeNumber`); the field itself keeps what was typed. */
    value?: string;
    defaultValue?: string;
    onValueChange?: (value: string) => void;
    /** A native input styled by `className` alone, for forms that do not use the shared Input. */
    plain?: boolean;
  };

/**
 * Text field for money, mileage and engine size. A `name` goes to a hidden input, so native GET forms
 * and `FormData` receive the normalized number. Until hydration it stays on the visible field: a form sent
 * without JavaScript must carry what was typed.
 */
export default function NumberInput({
  value, defaultValue = '', onValueChange, integer, min, max, plain, name,
  onBlur, onInvalid, 'aria-invalid': ariaInvalid, 'aria-describedby': describedBy, ...props
}: Props) {
  const ref = useRef<HTMLInputElement>(null);
  const errorId = useId();
  const [text, setText] = useState(value ?? defaultValue);
  const [touched, setTouched] = useState(false);
  const hydrated = useHydrated();
  // The parent changed the number itself (reset, VIN, restored draft): show its value.
  if (value !== undefined && value !== normalizeNumber(text)) setText(value);

  const error = numberError(text, { integer, min, max });
  useLayoutEffect(() => {
    ref.current?.setCustomValidity(error);
  }, [error]);
  // A form that already shows its own error for this field keeps the only message.
  const shown = touched && !ariaInvalid ? error : '';

  const Field = plain ? 'input' : Input;
  return (
    <>
      <Field
        {...props}
        ref={ref}
        name={hydrated ? undefined : name}
        type="text"
        inputMode={integer ? 'numeric' : 'decimal'}
        value={text}
        aria-invalid={ariaInvalid || !!shown}
        aria-describedby={[describedBy, shown ? errorId : ''].filter(Boolean).join(' ') || undefined}
        onChange={e => {
          setText(e.target.value);
          // Once the value is right again, the next mistake waits for the field to be left.
          if (!numberError(e.target.value, { integer, min, max })) setTouched(false);
          onValueChange?.(normalizeNumber(e.target.value));
        }}
        onBlur={e => {
          // Not on the way to a button: a message appearing under the pointer would swallow the click.
          if (e.relatedTarget?.matches('input, select, textarea')) setTouched(true);
          onBlur?.(e);
        }}
        onInvalid={e => {
          setTouched(true);
          onInvalid?.(e);
        }}
      />
      {name && hydrated && <input type="hidden" name={name} value={normalizeNumber(text)} />}
      <FieldError id={errorId} text={shown} />
    </>
  );
}
