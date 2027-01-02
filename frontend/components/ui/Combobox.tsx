'use client';
/**
 * A text field with its own list of suggestions (combobox + listbox per ARIA). Used instead of <datalist>,
 * which in-app browsers (Telegram) do not show. Free text stays possible: the parent owns the value and the options.
 */
import { useEffect, useRef, useState, type ComponentProps, type KeyboardEvent, type ReactNode } from 'react';
import { X } from 'lucide-react';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { isPlainEnter } from '@/lib/keyboard';
import { cn, ICON_STROKE } from '@/lib/utils';

export interface ComboboxOption {
  key: string | number;
  label: string;
}

/** Closing with a delay: on iOS a touch removes focus before the click on the item has time to fire. */
const BLUR_DELAY_MS = 150;

type InputProps = Omit<ComponentProps<'input'>, 'id' | 'value' | 'onChange' | 'className'>;

interface Props<T extends ComboboxOption> extends InputProps {
  id: string;
  label: string;
  value: string;
  onType: (text: string) => void;
  options: T[];
  onPick: (option: T) => void;
  /** The «×» button; by default it empties the text. */
  onClear?: () => void;
  /** A line of the list that is not an option: loading, nothing found, an error. */
  status?: ReactNode;
  /** Enter takes the first option without the arrows. */
  autoHighlight?: boolean;
  /** A visible line under the field. */
  hint?: string;
  error?: string;
  labelClassName?: string;
  inputClassName?: string;
}

export default function Combobox<T extends ComboboxOption>({
  id, label, value, onType, options, onPick, onClear, status, autoHighlight = false, hint, error,
  labelClassName = FIELD_LABEL_CLASS, inputClassName = FIELD_CLASS, disabled, onFocus, onBlur, ...input
}: Props<T>) {
  const [isOpen, setIsOpen] = useState(false);
  const [moved, setMoved] = useState<number | null>(null);
  const ref = useRef<HTMLInputElement>(null);
  const blurTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(blurTimer.current), []);

  // Nothing to suggest when the only option is what the field already says: the list would just cover the page.
  const shown = options.length === 1 && options[0].label === value ? [] : options;
  const showList = isOpen && !disabled && (shown.length > 0 || !!status);
  const first = autoHighlight && shown.length ? 0 : -1;
  const highlighted = moved === null || moved >= shown.length ? first : moved;

  const close = () => {
    setIsOpen(false);
    setMoved(null);
  };

  const pick = (option: T) => {
    close();
    onPick(option);
  };

  const move = (step: 1 | -1) => {
    if (!shown.length) return;
    const next = highlighted < 0 && step < 0 ? shown.length - 1 : (highlighted + step + shown.length) % shown.length;
    setMoved(next);
    document.getElementById(`${id}-option-${next}`)?.scrollIntoView?.({ block: 'nearest' });
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (showList) move(e.key === 'ArrowDown' ? 1 : -1);
      else setIsOpen(true);
    } else if (isPlainEnter(e)) {
      const option = showList ? shown[highlighted] : undefined;
      // an option that repeats the text is not a choice: Enter sends the form
      if (option && option.label !== value) {
        e.preventDefault();
        pick(option);
      } else close();
    } else if (e.key === 'Escape' && showList) {
      e.preventDefault();
      close();
    }
  };

  const describedBy = [error && `${id}-error`, hint && `${id}-hint`, input['aria-describedby']].filter(Boolean).join(' ');
  const clearable = !!value && !disabled;

  return (
    <div className="relative w-full">
      <label id={`${id}-label`} htmlFor={id} className={labelClassName}>{label}</label>
      <div className="relative">
        <input
          {...input}
          ref={ref}
          id={id}
          type="text"
          role="combobox"
          autoComplete="off"
          aria-expanded={showList}
          aria-controls={`${id}-listbox`}
          aria-autocomplete="list"
          aria-activedescendant={showList && highlighted >= 0 ? `${id}-option-${highlighted}` : undefined}
          aria-describedby={describedBy || undefined}
          aria-invalid={!!error}
          disabled={disabled}
          value={value}
          onChange={(e) => { setMoved(null); setIsOpen(true); onType(e.target.value); }}
          onFocus={(e) => { window.clearTimeout(blurTimer.current); setIsOpen(true); onFocus?.(e); }}
          onClick={() => setIsOpen(true)}
          onBlur={(e) => { blurTimer.current = window.setTimeout(close, BLUR_DELAY_MS); onBlur?.(e); }}
          onKeyDown={handleKeyDown}
          className={cn(inputClassName, clearable && 'pr-11')}
        />
        {clearable && (
          <button
            type="button"
            aria-label="Очистити поле"
            aria-describedby={`${id}-label`}
            className="absolute inset-y-0 right-0 flex min-w-11 items-center justify-center rounded-md text-muted-foreground hover:text-foreground"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
              if (onClear) onClear();
              else onType('');
              ref.current?.focus();
              setMoved(null);
              setIsOpen(true);
            }}
          >
            <X className="size-4" strokeWidth={ICON_STROKE} aria-hidden="true" />
          </button>
        )}
      </div>
      {hint && <p id={`${id}-hint`} className="mt-1 text-xs text-muted-foreground">{hint}</p>}

      {showList && (
        <ul
          id={`${id}-listbox`}
          role="listbox"
          aria-label="Підказки"
          // the field keeps its focus while the list is scrolled or an option is pressed
          onMouseDown={(e) => e.preventDefault()}
          className="absolute z-30 mt-1 max-h-60 w-full min-w-48 overflow-auto overscroll-contain rounded-lg border border-border bg-popover py-1 text-popover-foreground shadow-lg"
        >
          {status}
          {shown.map((option, index) => (
            <li
              key={option.key}
              id={`${id}-option-${index}`}
              role="option"
              aria-selected={index === highlighted}
              // pointerdown keeps focus in the field (on iOS blur comes before mousedown); selection — on pointerup,
              // which a scrolling finger does not send; click is what a screen reader sends
              onPointerDown={(e) => e.preventDefault()}
              onPointerUp={() => pick(option)}
              onClick={() => pick(option)}
              onMouseEnter={() => setMoved(index)}
              className={`flex min-h-11 cursor-pointer items-center px-3 py-2 text-sm ${index === highlighted ? 'bg-primary text-primary-foreground' : 'text-foreground hover:bg-secondary'}`}
            >
              {option.label}
            </li>
          ))}
        </ul>
      )}

      {error && <p id={`${id}-error`} role="alert" className="mt-1 text-xs text-destructive">{error}</p>}
    </div>
  );
}
