'use client';
import { useCallback, useEffect, useId, useImperativeHandle, useRef, useState, type Ref } from 'react';
import Image from 'next/image';
import { isLocalMediaUrl } from '@/lib/media';
import { localApi, type FailedUpload } from '@/api/local';
import { LocalConfig, LocalListingImage } from '@/lib/types';
import { ApiError, firstDataMessage } from '@/lib/errors';
import { checkPhotos, minPhotosError, photoHint } from './photo-limits';
import { ArrowLeft, ArrowRight, Camera, RotateCw } from 'lucide-react';
import UndoDelete from './UndoDelete';
import PhotoUploadStatus, { type UploadProgress } from './PhotoUploadStatus';

interface Props {
  listingId: number;
  config: LocalConfig;
  initial?: LocalListingImage[];
  /** The ad is already checked: any change of its photos sends it to moderation again. */
  remoderates?: boolean;
  ref?: Ref<PhotoUploadHandle>;
}

export interface PhotoUploadHandle {
  /** Sends the deletion that still waits for «Повернути»; false if the server refused it. */
  flush: () => Promise<boolean>;
  /** Whether the server has taken any change of the photos since the form was opened. */
  changed: () => boolean;
}

interface PendingDelete { img: LocalListingImage; index: number }

const UNDO_MS = 10_000;

type PhotoAction = 'earlier' | 'later' | 'rotate';

// aria-disabled, not disabled: a disabled button drops the keyboard focus.
const TOOL_CLASS = 'flex-1 min-h-8 flex items-center justify-center rounded border border-border bg-card '
  + 'text-foreground hover:bg-muted aria-disabled:opacity-40 aria-disabled:cursor-default';

/** The first photo of the list is the main one, as on the server. */
const firstIsMain = (list: LocalListingImage[]) => list.map((img, idx) => ({ ...img, is_primary: idx === 0 }));

export default function PhotoUploadBlock({ listingId, config, initial = [], remoderates = false, ref }: Props) {
  const [images, setImages] = useState<LocalListingImage[]>(initial);
  const [progress, setProgress] = useState<UploadProgress | null>(null);
  const [failed, setFailed] = useState<FailedUpload[]>([]);
  const uploading = progress !== null;
  const [error, setError] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);
  const gridRef = useRef<HTMLDivElement>(null);
  const warningId = useId();
  const [busy, setBusy] = useState(false); // one change of order or picture at a time
  const [announcement, setAnnouncement] = useState('');
  // Moving a tile drops the focus from its button: it is given back after the render.
  const [refocus, setRefocus] = useState<{ id: number; action: PhotoAction } | null>(null);

  // The request waits for UNDO_MS: a deleted file cannot be restored on the server.
  const [pending, setPending] = useState<PendingDelete | null>(null);
  const pendingRef = useRef<PendingDelete | null>(null);
  const inFlight = useRef<Promise<boolean>>(Promise.resolve(true));
  const changedRef = useRef(false);

  const flush = useCallback((keepalive = false): Promise<boolean> => {
    const item = pendingRef.current;
    if (!item) return inFlight.current;
    pendingRef.current = null;
    setPending(null);
    const request = localApi.deleteImage(listingId, item.img.id, keepalive).then(
      () => {
        changedRef.current = true;
        // The server makes the next photo in order the main one.
        if (item.img.is_primary) setImages(firstIsMain);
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

  useImperativeHandle(ref, () => ({ flush: () => flush(), changed: () => changedRef.current }), [flush]);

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

  useEffect(() => {
    if (!refocus) return;
    gridRef.current?.querySelector<HTMLElement>(`[data-photo="${refocus.id}-${refocus.action}"]`)?.focus();
  }, [refocus]);

  const locked = busy || uploading;

  async function change(request: () => Promise<void>, failure: string) {
    if (locked) return;
    setBusy(true);
    setError('');
    setAnnouncement('');
    try {
      // The server still counts the photo that waits for deletion; a refused deletion reports itself.
      if (await flush()) {
        await request();
        changedRef.current = true;
      }
    } catch (err: unknown) {
      const fromServer = err instanceof ApiError && err.status < 500 ? firstDataMessage(err.data) : null;
      setError(fromServer ?? failure);
    } finally {
      setBusy(false);
    }
  }

  function handleMove(img: LocalListingImage, action: 'earlier' | 'later') {
    const from = images.findIndex(i => i.id === img.id);
    const to = action === 'earlier' ? from - 1 : from + 1;
    if (to < 0 || to >= images.length) return;
    void change(async () => {
      const ids = images.toSpliced(from, 1).toSpliced(to, 0, img).map(i => i.id);
      setImages(await localApi.reorderImages(listingId, ids));
      setRefocus({ id: img.id, action });
      setAnnouncement(`Фото переміщено на місце ${to + 1} з ${ids.length}.`);
    }, 'Не вдалося змінити порядок фото.');
  }

  function handleRotate(img: LocalListingImage, number: number) {
    void change(async () => {
      const turned = await localApi.rotateImage(listingId, img.id);
      setImages(cur => cur.map(i => (i.id === img.id ? turned : i)));
      setAnnouncement(`Фото ${number} обернуто на 90°.`);
    }, 'Не вдалося обернути фото.');
  }

  async function upload(files: File[]) {
    const { accepted, error: checkError } = checkPhotos(files, config, images.length);
    setError(checkError);
    if (!accepted.length) return;
    setFailed([]);
    setProgress({ done: 0, total: accepted.length });
    await flush(); // the server still counts the photo that waits for deletion
    const result = await localApi.uploadImages(
      listingId, accepted, done => setProgress({ done, total: accepted.length }));
    if (result.created.length) changedRef.current = true;
    setImages(cur => [...cur, ...result.created]);
    setFailed(result.failed);
    setProgress(null);
  }

  function handleFiles(e: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.target.files ?? []);
    e.target.value = '';
    void upload(files);
  }

  function handleDelete(img: LocalListingImage) {
    if (busy) return; // the answer to a move would bring the photo back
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
    if (busy) return;
    try {
      await localApi.setPrimaryImage(listingId, imgId);
      changedRef.current = true;
      setImages(cur => firstIsMain(cur.toSorted((a, b) => Number(b.id === imgId) - Number(a.id === imgId))));
      setRefocus({ id: imgId, action: 'later' });
    } catch {
      setError('Не вдалося призначити головне фото.');
    }
  }

  const imgSrc = (img: LocalListingImage) =>
    img.image ?? img.source_url ?? '/placeholder-car.svg';

  const missing = minPhotosError(config, images.length);
  // Read out with each button that changes the order or the picture.
  const warnedBy = remoderates ? warningId : undefined;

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
          disabled={locked || images.length >= config.max_photos}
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

      <PhotoUploadStatus progress={progress} failed={failed} onRetry={files => void upload(files)} />

      <UndoDelete itemKey={pending?.img.id ?? null} onUndo={handleUndo} />

      {remoderates && images.length > 0 && (
        <p id={warningId} className="text-xs text-foreground bg-warning/15 border border-warning rounded px-2 py-1">
          Зміна фото (порядок, поворот, головне фото, додавання чи видалення) поверне оголошення на модерацію:
          до перевірки його не буде видно в каталозі.
        </p>
      )}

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
        <div ref={gridRef} className="grid grid-cols-3 sm:grid-cols-4 gap-2">
          {images.map((img, idx) => (
            <div key={img.id} data-testid="photo-tile" className="space-y-1">
              <div className="relative group aspect-square rounded-lg overflow-hidden border border-border">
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
                      aria-describedby={warnedBy}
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
              <div className="flex gap-1">
                <button
                  type="button"
                  title="Раніше"
                  aria-label={`Перемістити фото ${idx + 1} раніше`}
                  aria-disabled={locked || idx === 0}
                  aria-describedby={warnedBy}
                  data-photo={`${img.id}-earlier`}
                  onClick={() => handleMove(img, 'earlier')}
                  className={TOOL_CLASS}
                >
                  <ArrowLeft className="size-4" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  title="Пізніше"
                  aria-label={`Перемістити фото ${idx + 1} пізніше`}
                  aria-disabled={locked || idx === images.length - 1}
                  aria-describedby={warnedBy}
                  data-photo={`${img.id}-later`}
                  onClick={() => handleMove(img, 'later')}
                  className={TOOL_CLASS}
                >
                  <ArrowRight className="size-4" aria-hidden="true" />
                </button>
                {img.image && (
                  <button
                    type="button"
                    title="Обернути на 90°"
                    aria-label={`Обернути фото ${idx + 1} на 90°`}
                    aria-disabled={locked}
                    aria-describedby={warnedBy}
                    onClick={() => handleRotate(img, idx + 1)}
                    className={TOOL_CLASS}
                  >
                    <RotateCw className="size-4" aria-hidden="true" />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
      <p role="status" className="sr-only">{announcement}</p>
    </div>
  );
}
