'use client';
import { useState, type ComponentProps } from 'react';
import { Eye, EyeOff } from 'lucide-react';
import { keepFieldFocus } from '@/lib/form-errors';
import { cn, ICON_STROKE } from '@/lib/utils';

type Props = Omit<ComponentProps<'input'>, 'type'>;

/** A password field with a show/hide toggle. */
export default function PasswordInput({ className, ...props }: Props) {
  const [shown, setShown] = useState(false);
  const Icon = shown ? EyeOff : Eye;
  return (
    <div className="relative">
      <input {...props} type={shown ? 'text' : 'password'} autoCapitalize="none" spellCheck={false}
        className={cn('min-h-11', className, 'pr-12')} />
      {/* Named by hidden text, not aria-label: a label locator for «Пароль» must find the field only. */}
      <button type="button" aria-pressed={shown} onMouseDown={keepFieldFocus} onClick={() => setShown(v => !v)}
        className="absolute inset-y-0 right-0 my-auto flex size-11 items-center justify-center rounded-lg text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
        <Icon className="size-5" strokeWidth={ICON_STROKE} aria-hidden="true" />
        <span className="sr-only">Показати пароль</span>
      </button>
    </div>
  );
}
