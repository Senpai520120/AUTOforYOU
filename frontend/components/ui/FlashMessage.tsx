'use client';
import { Info, X } from 'lucide-react';
import { useFlash } from '@/lib/use-flash';
import { ICON_STROKE } from '@/lib/utils';

/** A one-time message after a navigation (e.g. «видалення акаунта заплановано»). */
export default function FlashMessage() {
  const { text, dismiss } = useFlash();

  if (!text) return null;
  return (
    <div role="status" data-testid="flash-message"
      className="mb-6 flex items-start gap-3 rounded-xl border border-primary/30 bg-primary/5 p-4 text-sm text-foreground">
      <Info className="mt-0.5 size-5 shrink-0 text-link" strokeWidth={ICON_STROKE} aria-hidden="true" />
      <p className="flex-1">{text}</p>
      <button type="button" onClick={dismiss} aria-label="Закрити"
        className="-m-2 inline-flex size-11 items-center justify-center rounded-md text-muted-foreground hover:text-foreground">
        <X className="size-5" strokeWidth={ICON_STROKE} aria-hidden="true" />
      </button>
    </div>
  );
}
