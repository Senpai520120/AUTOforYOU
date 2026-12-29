'use client';
import { useId, useLayoutEffect, useRef, useState, type ChangeEvent } from 'react';
import { ChevronDown, CircleAlert, CircleCheck } from 'lucide-react';
import { FIELD_CLASS } from '@/components/local/field-classes';
import { DEFAULT_COUNTRY, PHONE_COUNTRIES, phoneStateError, phoneText, phoneValue, readPhone, type PhoneState } from '@/lib/phone';
import { useFieldTypedBeforeLoad } from '@/lib/use-typed-before-load';
import { cn, ICON_STROKE } from '@/lib/utils';

interface Props {
  /** For `<label htmlFor>`: the label belongs to the number, the list of countries has its own name. */
  id: string;
  /** Full number, «+380671234567»; older spellings are read too. */
  value?: string;
  defaultValue?: string;
  onValueChange?: (value: string) => void;
  /** Puts the full number into `FormData`. */
  name?: string;
  required?: boolean;
  /** In a dialog: the focus goes to the number, not to the list of countries before it. */
  autoFocus?: boolean;
  /** Error of the form or of the server; it replaces the field's own message. */
  error?: string;
}

const digitsIn = (text: string) => text.replace(/\D/g, '').length;

/** Where the caret goes in the reformatted text so that the same digits stay to the right of it. */
function caretPosition(text: string, digitsAfter: number, beforeNextDigit: boolean): number {
  let position = text.length;
  while (position > 0 && digitsIn(text.slice(position)) < digitsAfter) position -= 1;
  if (beforeNextDigit) return position;
  // Spaces are skipped, the plus is not: digits typed before it would lose the code.
  while (position > 0 && /[^\d+]/.test(text[position - 1])) position -= 1;
  return position;
}

/** Country code from a list, spaces put by the site, and «Номер підходить» before the form is sent. */
export default function PhoneInput({ id, value, defaultValue = '', onValueChange, name, required, autoFocus, error }: Props) {
  const ref = useRef<HTMLInputElement>(null);
  const messageId = useId();
  const codeId = useId();
  const [phone, setPhone] = useState<PhoneState>(() => readPhone(value ?? defaultValue));
  const [seen, setSeen] = useState(value);
  const [touched, setTouched] = useState(false);
  // The parent changed the number itself (profile loaded, form reset).
  if (value !== seen) {
    setSeen(value);
    setPhone(readPhone(value ?? '', phone.country));
  }

  const ownError = phoneStateError(phone);
  useLayoutEffect(() => {
    ref.current?.setCustomValidity(ownError);
  }, [ownError]);
  // Extra digits cannot be fixed by typing on, so they are reported at once; the rest waits for the end of typing.
  const tooLong = !phone.codeUnknown && phone.digits.length > phone.country.max;
  const message = error || (touched || tooLong ? ownError : '');
  const fits = !message && !ownError && !!phone.digits;

  const change = (next: PhoneState) => {
    const full = phoneValue(next);
    setPhone(next);
    // The message waits for the field to be left again: a screen reader would read it out after every digit.
    setTouched(false);
    if (value !== undefined) setSeen(full);
    onValueChange?.(full);
  };

  useFieldTypedBeforeLoad(ref, phoneText(phone), typed => change(readPhone(typed, phone.country)));

  const onType = (event: ChangeEvent<HTMLInputElement>) => {
    const field = event.currentTarget;
    const digitsAfter = digitsIn(field.value.slice(field.selectionEnd ?? field.value.length));
    const next = readPhone(field.value, phone.country);
    const text = phoneText(next);
    const deletedForward = (event.nativeEvent as InputEvent).inputType === 'deleteContentForward';
    // Set here and not by the next render: React would move the caret to the end.
    field.value = text;
    const caret = caretPosition(text, digitsAfter, deletedForward);
    field.setSelectionRange(caret, caret);
    change(next);
  };

  return (
    <div>
      <div className="flex gap-2">
        <div className="relative shrink-0">
          {/* The native list lies over the short label: closed it shows only the code, open - the names. */}
          <select
            aria-label="Код країни"
            autoComplete="off"
            value={phone.country.iso}
            onChange={(e) => change({
              country: PHONE_COUNTRIES.find((c) => c.iso === e.target.value) ?? DEFAULT_COUNTRY,
              digits: phone.digits,
              codeUnknown: false,
            })}
            className="peer absolute inset-0 z-10 size-full cursor-pointer appearance-none text-base opacity-0"
          >
            {PHONE_COUNTRIES.map((c) => <option key={c.iso} value={c.iso}>{c.name} (+{c.code})</option>)}
          </select>
          <span aria-hidden="true" data-testid="phone-code"
            className={cn(FIELD_CLASS, 'flex items-center gap-1.5 whitespace-nowrap peer-focus-visible:border-ring peer-focus-visible:ring-2 peer-focus-visible:ring-ring')}>
            <span className="text-muted-foreground">{phone.country.iso}</span>
            +{phone.country.code}
            <ChevronDown className="size-4 text-muted-foreground" strokeWidth={ICON_STROKE} />
          </span>
        </div>
        <input
          ref={ref}
          id={id}
          type="tel"
          inputMode="tel"
          autoComplete="tel"
          required={required}
          autoFocus={autoFocus}
          placeholder={phone.country.example}
          value={phoneText(phone)}
          onChange={onType}
          onBlur={() => setTouched(true)}
          onInvalid={() => setTouched(true)}
          aria-invalid={message ? true : undefined}
          aria-describedby={message ? `${codeId} ${messageId}` : codeId}
          className={FIELD_CLASS}
        />
      </div>
      <span id={codeId} className="sr-only">Код країни +{phone.country.code}</span>
      {name && <input type="hidden" name={name} value={phoneValue(phone)} />}
      {/* The line is always there: a message that pushed the page down would move the button from under the pointer. */}
      <div className="mt-1.5 min-h-5 text-sm">
        {message && (
          <span id={messageId} role="alert" data-testid="phone-error" className="flex items-start gap-1.5 text-destructive">
            <CircleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
            <span>{message}</span>
          </span>
        )}
        <span role="status">
          {fits && (
            <span className="flex items-start gap-1.5 text-success">
              <CircleCheck className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
              Номер підходить
            </span>
          )}
        </span>
      </div>
    </div>
  );
}
