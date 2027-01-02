'use client';
import { useEffect, useRef } from 'react';
import MediaImage from '@/components/ui/MediaImage';
import { ChevronLeft, ChevronRight, X } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';
import PhotoStrip from '@/components/local/PhotoStrip';

const CONTROL =
  'inline-flex size-11 shrink-0 items-center justify-center rounded-full text-white hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-white';

/**
 * Full-screen photo gallery (9.10) on a native modal <dialog>: the browser keeps the focus inside and closes it
 * on Escape. No animations, so there is nothing to reduce. Mount it only while the gallery is open.
 */
export default function PhotoViewer({ photos, index, onIndexChange, onError, onClose, label = 'Фото авто на весь екран', direct }: {
  photos: { src: string; alt: string }[];
  index: number;
  onIndexChange: (index: number) => void;
  onError?: (index: number) => void;
  onClose: () => void;
  label?: string;
  /** The browser takes the files itself: private ones need its session cookie, which the image optimizer has not. */
  direct?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  // No close() on unmount: its close event would shut the gallery again when React re-runs effects in dev.
  useEffect(() => { ref.current?.showModal(); }, []);

  const many = photos.length > 1;
  const step = (delta: number) => onIndexChange((index + delta + photos.length) % photos.length);

  return (
    <dialog
      ref={ref}
      aria-label={label}
      data-testid="photo-viewer"
      onClose={onClose}
      onKeyDown={(e) => {
        if (!many || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return;
        e.preventDefault();
        step(e.key === 'ArrowLeft' ? -1 : 1);
      }}
      className="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none flex-col overscroll-contain border-0 bg-black p-2 text-white open:flex backdrop:overflow-hidden backdrop:overscroll-contain"
    >
      <div className="flex justify-end">
        <button type="button" className={CONTROL} aria-label="Закрити" onClick={() => ref.current?.close()}>
          <X className="size-6" strokeWidth={ICON_STROKE} aria-hidden="true" />
        </button>
      </div>
      <div className="relative min-h-0 flex-1">
        <PhotoStrip count={photos.length} index={index} onIndexChange={onIndexChange} testId="photo-viewer-strip"
          renderPhoto={(i, current) => (
            <MediaImage
              key={photos[i].src}
              src={photos[i].src}
              alt={current ? photos[i].alt : ''}
              fill
              className="object-contain"
              sizes="100vw"
              unoptimized={direct}
              onError={() => onError?.(i)}
            />
          )} />
      </div>
      {many && (
        <div className="flex items-center justify-center gap-6 pt-2">
          <button type="button" className={CONTROL} aria-label="Попереднє фото" onClick={() => step(-1)}>
            <ChevronLeft className="size-6" strokeWidth={ICON_STROKE} aria-hidden="true" />
          </button>
          <p className="min-w-16 text-center text-sm tabular-nums" aria-live="polite" data-testid="photo-counter">
            {index + 1} з {photos.length}
          </p>
          <button type="button" className={CONTROL} aria-label="Наступне фото" onClick={() => step(1)}>
            <ChevronRight className="size-6" strokeWidth={ICON_STROKE} aria-hidden="true" />
          </button>
        </div>
      )}
    </dialog>
  );
}
