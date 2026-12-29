'use client';
import { useEffect, useRef } from 'react';

/**
 * «Фото видалено» + «Повернути». The status region stays on the page, so a screen reader announces the
 * change;
 * focus moves to the undo button because the pressed delete button is gone.
 */
export default function UndoDelete({ itemKey, onUndo }: { itemKey: number | null; onUndo: () => void }) {
  const buttonRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (itemKey !== null) buttonRef.current?.focus({ preventScroll: true });
  }, [itemKey]);

  return (
    <div role="status" data-testid="undo-delete" className="empty:hidden">
      {itemKey !== null && (
        <p className="flex items-center justify-between gap-3 rounded-lg border border-border bg-muted px-3 py-1 text-sm text-foreground">
          Фото видалено
          <button ref={buttonRef} type="button" onClick={onUndo} className="min-h-11 px-2 font-medium text-link underline">
            Повернути
          </button>
        </p>
      )}
    </div>
  );
}
