'use client';
import { useEffect, useId, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

interface Props {
  /** Heading: aria-labelledby points to it. */
  title: string;
  onClose: () => void;
  children: React.ReactNode;
  /** Tailwind class of the maximum width of the window. */
  maxWidth?: string;
  /** The «×» button in the header (aria-label «Закрити»). */
  showClose?: boolean;
  /** Close on a click on the backdrop. */
  closeOnBackdrop?: boolean;
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Modal window: role="dialog", Esc and a click on the backdrop close it,
 * focus goes inside and returns to the source button, Tab does not leave the bounds.
 * Render only when the window is open: `{open && <Modal …/>}`.
 */
export default function Modal({
  title, onClose, children, maxWidth = 'max-w-md', showClose = false, closeOnBackdrop = true,
}: Props) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  // Remembered while rendering: by the time of an effect the autoFocus of a child has already moved the focus inside.
  const [source] = useState(() => (typeof document === 'undefined' ? null : document.activeElement as HTMLElement | null));
  const onCloseRef = useRef(onClose);
  useEffect(() => { onCloseRef.current = onClose; });

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    // The child element's autoFocus may have already worked — then we do not touch it.
    if (!dialog.contains(document.activeElement)) {
      const first = dialog.querySelector<HTMLElement>(FOCUSABLE);
      (first ?? dialog).focus();
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onCloseRef.current();
        return;
      }
      if (e.key !== 'Tab') return;
      const items = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (items.length === 0) {
        e.preventDefault();
        dialog.focus();
        return;
      }
      const firstEl = items[0];
      const lastEl = items[items.length - 1];
      const active = document.activeElement;
      if (e.shiftKey && (active === firstEl || active === dialog || !dialog.contains(active))) {
        e.preventDefault();
        lastEl.focus();
      } else if (!e.shiftKey && (active === lastEl || !dialog.contains(active))) {
        e.preventDefault();
        firstEl.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      if (source?.isConnected) source.focus();
    };
  }, [source]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center overflow-hidden overscroll-contain bg-black/50 p-4"
      onMouseDown={e => { if (closeOnBackdrop && e.target === e.currentTarget) onClose(); }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className={`bg-card text-card-foreground rounded-2xl shadow-xl w-full ${maxWidth} max-h-[90dvh] overflow-y-auto overscroll-contain p-6 outline-none`}
      >
        {showClose ? (
          <div className="flex items-start justify-between gap-3 mb-3">
            <h2 id={titleId} className="text-lg font-medium text-foreground">{title}</h2>
            <button
              type="button"
              onClick={onClose}
              aria-label="Закрити"
              className="-m-2 inline-flex size-11 items-center justify-center rounded-md text-muted-foreground hover:text-foreground"
            >
              <X className="size-5" strokeWidth={ICON_STROKE} aria-hidden="true" />
            </button>
          </div>
        ) : (
          <h2 id={titleId} className="text-lg font-medium text-foreground mb-3">{title}</h2>
        )}
        {children}
      </div>
    </div>
  );
}
