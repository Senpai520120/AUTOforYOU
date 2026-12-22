'use client';
import { useCallback, useEffect, useImperativeHandle, useRef, useState, type Ref } from 'react';
import Image from 'next/image';
import { isLocalMediaUrl } from '@/lib/media';
import { localApi } from '@/api/local';
import { LocalConfig, LocalListingImage } from '@/lib/types';
import { ApiError, firstDataMessage } from '@/lib/errors';
import { checkPhotos, minPhotosError, photoHint } from './photo-limits';
import { Camera } from 'lucide-react';
import UndoDelete from './UndoDelete';

interface Props {
  listingId: number;
  config: LocalConfig;
  initial?: LocalListingImage[];
  ref?: Ref<PhotoUploadHandle>;
}

export interface PhotoUploadHandle {
  /** Sends the deletion that still waits for «Повернути»; false if the server refused it. */
  flush: () => Promise<boolean>;
}

interface PendingDelete { img: LocalListingImage; index: number }

const UNDO_MS = 10_000;

export default function PhotoUploadBlock({ listingId, config, initial = [], ref }: Props) {
  const [images, setImages] = useState<LocalListingImage[]>(initial);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  // The request waits for UNDO_MS: a deleted file cannot be restored on the server.
  const [pending, setPending] = useState<PendingDelete | null>(null);
  const pendingRef = useRef<PendingDelete | null>(null);
  const inFlight = useRef<Promise<boolean>>(Promise.resolve(true));

  const flush = useCallback((keepalive = false): Promise<boolean> => {
    const item = pendingRef.current;
    if (!item) return inFlight.current;
    pendingRef.current = null;
    setPending(null);
    const request = localApi.deleteImage(listingId, item.img.id, keepalive).then(
      () => {
        // The server makes the oldest remaining photo the main one.
        if (item.img.is_primary) {
          setImages(cur => {
            const next = Math.min(...cur.map(i => i.id));
            return cur.map(i => ({ ...i, is_primary: i.id === next }));
          });
        }
        return true;
      },
      (err: unknown) => {
        setImages(cur => cur.toSpliced(item.index, 0, item.img));
        const fromServer = err instanceof ApiError && err.status < 500 ? firstDataMessage(err.data) : null;
        setError(fromServer ?? 'Не вдалося видалити фото.');
        return false;
      },
    );
    const all = Promise.all([inFlight.current, request]).then(r => r.every(Boolean));
    inFlight.current = all;
    // A refusal is reported once: the next save must not be blocked by it.
    void all.then(() => { if (inFlight.current === all) inFlight.current = Promise.resolve(true); });
    return all;
  }, [listingId]);

  useImperativeHandle(ref, () => ({ flush: () => flush() }), [flush]);

  useEffect(() => {
    if (!pending) return;
    const timer = setTimeout(() => void flush(), UNDO_MS);
    return () => clearTimeout(timer);
  }, [pending, flush]);

  // Leaving the page confirms the deletion.
  useEffect(() => {
    const onHide = () => void flush(true);
    window.addEventListener('pagehide', onHide);
    return () => {
      window.removeEventListener('pagehide', onHide);
      void flush(true);
    };
  }, [flush]);

  async function handleFiles(e: React.ChangeEvent<HTMLInputElement>) {
    const { accepted, error: checkError } = checkPhotos(Array.from(e.target.files ?? []), config, images.length);
    setError(checkError);
    if (!accepted.length) {
      if (inputRef.current) inputRef.current.value = '';
      return;
    }
    setUploading(true);
    try {
      await flush(); // the server still counts the photo that waits for deletion
      const created = await localApi.uploadImages(listingId, accepted);
      setImages(cur => [...cur, ...created]);
    } catch (err: unknown) {
      const fromServer = err instanceof ApiError && err.status < 500 ? firstDataMessage(err.data) : null;
      setError(fromServer ?? 'Помилка завантаження.');
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  }

  function handleDelete(img: LocalListingImage) {
    setError('');
    if (config.min_photos && images.length - 1 < config.min_photos) {
      setError(`Не можна видалити: потрібно щонайменше ${config.min_photos} фото. Спершу додайте інше.`);
      return;
    }
    void flush(); // only the latest deletion can be undone
    const item = { img, index: images.findIndex(i => i.id === img.id) };
    pendingRef.current = item;
    setPending(item);
    setImages(cur => cur.filter(i => i.id !== img.id));
  }

  function handleUndo() {
    const item = pendingRef.current;
    if (!item) return;
    pendingRef.current = null;
    setPending(null);
    setImages(cur => cur.toSpliced(item.index, 0, item.img));
  }

  async function handleSetPrimary(imgId: number) {
    try {
      await localApi.setPrimaryImage(listingId, imgId);
      setImages(cur => cur.map(i => ({ ...i, is_primary: i.id === imgId })));
    } catch {
      setError('Не вдалося призначити головне фото.');
    }
  }

  const imgSrc = (img: LocalListingImage) =>
    img.image ?? img.source_url ?? '/placeholder-car.svg';

  const missing = minPhotosError(config, images.length);

  return (
    <div className="space-y-3">
      {missing && (
        <p role="status" className="text-xs text-foreground bg-warning/15 border border-warning rounded px-2 py-1">
          {missing}, щоб оголошення пройшло модерацію.
        </p>
      )}
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-foreground">
          Фото ({photoHint(config, images.length)})
        </p>
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={uploading || images.length >= config.max_photos}
          className="text-sm bg-link/10 hover:bg-link/20 disabled:opacity-50 text-link border border-link/30 rounded-lg px-3 py-1.5 transition-colors"
        >
          {uploading ? 'Завантаження...' : '+ Додати фото'}
        </button>
        <input
          ref={inputRef}
          type="file"
          accept={config.allowed_types.join(',')}
          multiple
          className="hidden"
          onChange={handleFiles}
        />
      </div>

      {error && (
        <p role="alert" className="text-xs text-destructive bg-destructive/10 border border-destructive/40 rounded-lg px-3 py-2">
          {error}
        </p>
      )}

      <UndoDelete itemKey={pending?.img.id ?? null} onUndo={handleUndo} />

      {images.length === 0 ? (
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className="w-full border-2 border-dashed border-border rounded-xl h-32 flex flex-col items-center justify-center gap-2 text-muted-foreground cursor-pointer hover:border-link/50 hover:text-link transition-colors"
        >
          <Camera className="size-6" strokeWidth={1.5} aria-hidden="true" />
          <span className="text-sm">Клацніть, щоб додати фото ({photoHint(config, 0).split(' · ').slice(1).join(', ')})</span>
        </button>
      ) : (
        <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
          {images.map((img, idx) => (
            <div key={img.id} className="relative group aspect-square rounded-lg overflow-hidden border border-border">
              <Image
                src={imgSrc(img)}
                alt={`Фото ${idx + 1} з ${images.length}`}
                fill
                className="object-cover"
                sizes="150px"
                unoptimized={isLocalMediaUrl(imgSrc(img))}
              />
              {img.is_primary && (
                <span className="absolute top-1 left-1 bg-primary text-primary-foreground text-[10px] font-medium px-1.5 py-0.5 rounded">
                  Головне
                </span>
              )}
              <div className="absolute inset-0 bg-black/40 opacity-100 sm:opacity-0 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100 transition-opacity flex items-center justify-center gap-2">
                {!img.is_primary && (
                  <button
                    type="button"
                    title="Зробити головним"
                    aria-label={`Зробити головним фото ${idx + 1}`}
                    onClick={() => handleSetPrimary(img.id)}
                    className="bg-card/90 hover:bg-card text-link text-xs font-medium px-2 py-1 min-h-8 min-w-8 rounded"
                  >
                    Гол.
                  </button>
                )}
                <button
                  type="button"
                  title="Видалити"
                  aria-label={`Видалити фото ${idx + 1}`}
                  onClick={() => handleDelete(img)}
                  className="bg-card/90 hover:bg-card text-destructive text-xs font-medium px-2 py-1 min-h-8 min-w-8 rounded"
                >
                  ✕
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
