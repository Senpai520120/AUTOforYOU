'use client';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { CircleAlert } from 'lucide-react';
import Modal from '@/components/ui/Modal';
import { Button } from '@/components/shadcn/button';
import { ICON_STROKE } from '@/lib/utils';
import {
  Crop, cropRect, initialCrop, maxZoom, outputSide, panCrop, zoomCrop,
} from '@/lib/avatar';

/** The canvas is drawn at twice the largest size it is shown at. */
const VIEW = 576;
const PREVIEWS = [64, 40];
/** Arrow keys move by this part of the view, Shift by four times as much. */
const KEY_STEP = 0.02;
const ZOOM_STEP = 0.1;
const JPEG_QUALITY = 0.92;

interface Props {
  image: HTMLImageElement;
  /** Uploads the square; a rejection carries the text for the person. */
  onSave: (picture: Blob) => Promise<void>;
  onCancel: () => void;
}

function draw(canvas: HTMLCanvasElement, image: HTMLImageElement, crop: Crop) {
  const context = canvas.getContext('2d');
  if (!context) return;
  const { left, top, side } = cropRect(crop, { width: image.naturalWidth, height: image.naturalHeight });
  context.imageSmoothingQuality = 'high';
  // Transparent parts become white, as the server stores them.
  context.fillStyle = '#fff';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, left, top, side, side, 0, 0, canvas.width, canvas.height);
}

function toJpeg(image: HTMLImageElement, crop: Crop): Promise<Blob> {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = outputSide(crop, { width: image.naturalWidth, height: image.naturalHeight });
  draw(canvas, image, crop);
  return new Promise((resolve, reject) => canvas.toBlob(
    (blob) => (blob ? resolve(blob) : reject(new Error('Не вдалося обробити фото.'))), 'image/jpeg', JPEG_QUALITY));
}

/** Choosing the round part of a photo. Nothing leaves the browser before «Зберегти». */
export default function AvatarCropDialog({ image, onSave, onCancel }: Props) {
  const size = { width: image.naturalWidth, height: image.naturalHeight };
  const limit = maxZoom(size);
  const [crop, setCrop] = useState(() => initialCrop(size));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const hintId = useId();
  const zoomId = useId();
  const viewRef = useRef<HTMLCanvasElement>(null);
  const previewsRef = useRef<(HTMLCanvasElement | null)[]>([]);
  /** Fingers or the mouse button held on the picture. */
  const pointers = useRef(new Map<number, { x: number; y: number }>());

  useEffect(() => {
    for (const canvas of [viewRef.current, ...previewsRef.current]) if (canvas) draw(canvas, image, crop);
  }, [image, crop]);

  const change = useCallback(
    (next: (crop: Crop, size: { width: number; height: number }) => Crop) => setCrop(
      (current) => next(current, { width: image.naturalWidth, height: image.naturalHeight })),
    [image],
  );

  /** A screen point as a part of the view, from 0 to 1. */
  const inView = (x: number, y: number) => {
    const box = viewRef.current!.getBoundingClientRect();
    return { u: (x - box.left) / box.width, v: (y - box.top) / box.height, side: box.width };
  };

  // React listens to the wheel passively, and the page behind must not scroll while the photo is zoomed.
  useEffect(() => {
    const canvas = viewRef.current;
    if (!canvas) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const { u, v } = inView(event.clientX, event.clientY);
      change((current, picture) => zoomCrop(current, picture, current.zoom * Math.exp(-event.deltaY / 500), u, v));
    };
    canvas.addEventListener('wheel', onWheel, { passive: false });
    return () => canvas.removeEventListener('wheel', onWheel);
  }, [change]);

  const onPointerDown = (event: React.PointerEvent<HTMLCanvasElement>) => {
    event.currentTarget.setPointerCapture(event.pointerId);
    pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
  };

  const onPointerMove = (event: React.PointerEvent<HTMLCanvasElement>) => {
    const held = pointers.current;
    const before = held.get(event.pointerId);
    if (!before) return;
    const now = { x: event.clientX, y: event.clientY };
    const other = [...held].find(([id]) => id !== event.pointerId)?.[1];
    held.set(event.pointerId, now);
    const { side } = inView(0, 0);
    if (!other) {
      change((current, picture) => panCrop(current, picture, now.x - before.x, now.y - before.y, side));
      return;
    }
    // Two fingers: the distance between them zooms, their middle drags.
    const spread = Math.hypot(now.x - other.x, now.y - other.y) / (Math.hypot(before.x - other.x, before.y - other.y) || 1);
    const middle = inView((now.x + other.x) / 2, (now.y + other.y) / 2);
    change((current, picture) => zoomCrop(
      panCrop(current, picture, (now.x - before.x) / 2, (now.y - before.y) / 2, side),
      picture, current.zoom * spread, middle.u, middle.v));
  };

  const release = (event: React.PointerEvent) => pointers.current.delete(event.pointerId);

  const onKeyDown = (event: React.KeyboardEvent) => {
    const step = KEY_STEP * (event.shiftKey ? 4 : 1);
    // The arrow moves the picture, as a drag does.
    const move: Record<string, [number, number]> = {
      ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step],
    };
    const zoom: Record<string, number> = { '+': ZOOM_STEP, '=': ZOOM_STEP, '-': -ZOOM_STEP };
    if (move[event.key]) {
      const [dx, dy] = move[event.key];
      change((current, picture) => panCrop(current, picture, dx, dy, 1));
    } else if (zoom[event.key]) {
      change((current, picture) => zoomCrop(current, picture, current.zoom + zoom[event.key]));
    } else return;
    event.preventDefault();
  };

  const save = async () => {
    setSaving(true);
    setError('');
    try {
      await onSave(await toJpeg(image, crop));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не вдалося зберегти фото.');
      setSaving(false);
    }
  };

  // While the photo is on its way, Esc must not pretend that it was dropped.
  const cancel = () => { if (!saving) onCancel(); };

  return (
    <Modal title="Фото профілю" onClose={cancel} closeOnBackdrop={false} maxWidth="max-w-sm">
      <div className="relative mx-auto w-full max-w-72 overflow-hidden rounded-lg bg-muted">
        <canvas
          ref={viewRef}
          width={VIEW}
          height={VIEW}
          tabIndex={0}
          role="application"
          aria-label="Область обрізання фото"
          aria-describedby={hintId}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={release}
          onPointerCancel={release}
          onKeyDown={onKeyDown}
          className="block aspect-square w-full cursor-grab touch-none active:cursor-grabbing"
        />
        {/* Everything outside the circle is dimmed: a huge shadow around a round window. */}
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 rounded-full shadow-[0_0_0_999px_rgb(0_0_0/0.55)] ring-2 ring-white" />
      </div>
      <p id={hintId} className="mt-2 text-center text-xs text-muted-foreground">
        Перетягуйте фото, щоб вибрати частину. Клавіші: стрілки — перемістити, + і − — масштаб.
      </p>

      <div className="mt-3 flex items-center gap-3">
        <label htmlFor={zoomId} className="text-sm text-foreground">Масштаб</label>
        <input
          id={zoomId}
          type="range"
          min={1}
          max={limit}
          step={0.01}
          value={crop.zoom}
          disabled={limit <= 1}
          onChange={(event) => { const zoom = Number(event.target.value); change((c, picture) => zoomCrop(c, picture, zoom)); }}
          className="h-11 min-w-0 flex-1 accent-primary disabled:opacity-50"
        />
      </div>

      <div className="mt-2 flex items-center justify-center gap-3" aria-hidden="true">
        <span className="text-xs text-muted-foreground">Як це виглядатиме</span>
        {PREVIEWS.map((side, index) => (
          <canvas
            key={side}
            ref={(canvas) => { previewsRef.current[index] = canvas; }}
            width={side * 2}
            height={side * 2}
            style={{ width: side, height: side }}
            className="rounded-full"
          />
        ))}
      </div>

      {error && (
        <p role="alert" className="mt-3 flex items-start gap-2 text-sm text-destructive">
          <CircleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
          {error}
        </p>
      )}
      <div className="mt-4 flex justify-end gap-3">
        <Button type="button" variant="outline" disabled={saving} onClick={onCancel}>Скасувати</Button>
        <Button type="button" disabled={saving} onClick={save}>{saving ? 'Зберігаємо…' : 'Зберегти'}</Button>
      </div>
    </Modal>
  );
}
