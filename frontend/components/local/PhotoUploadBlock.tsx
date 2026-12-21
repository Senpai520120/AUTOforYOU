'use client';
import { useRef, useState } from 'react';
import Image from 'next/image';
import { isLocalMediaUrl } from '@/lib/media';
import { localApi } from '@/api/local';
import { LocalConfig, LocalListingImage } from '@/lib/types';
import { ApiError, firstDataMessage } from '@/lib/errors';
import { checkPhotos, minPhotosError, photoHint } from './photo-limits';
import { Camera } from 'lucide-react';

interface Props {
  listingId: number;
  config: LocalConfig;
  initial?: LocalListingImage[];
  onChange?: (imgs: LocalListingImage[]) => void;
}

export default function PhotoUploadBlock({ listingId, config, initial = [], onChange }: Props) {
  const [images, setImages] = useState<LocalListingImage[]>(initial);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  function update(next: LocalListingImage[]) {
    setImages(next);
    onChange?.(next);
  }

  async function handleFiles(e: React.ChangeEvent<HTMLInputElement>) {
    const { accepted, error: checkError } = checkPhotos(Array.from(e.target.files ?? []), config, images.length);
    setError(checkError);
    if (!accepted.length) {
      if (inputRef.current) inputRef.current.value = '';
      return;
    }
    setUploading(true);
    try {
      const created = await localApi.uploadImages(listingId, accepted);
      update([...images, ...created]);
    } catch (err: unknown) {
      const fromServer = err instanceof ApiError && err.status < 500 ? firstDataMessage(err.data) : null;
      setError(fromServer ?? 'Помилка завантаження.');
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  }

  async function handleDelete(imgId: number) {
    try {
      await localApi.deleteImage(listingId, imgId);
      update(images.filter(i => i.id !== imgId));
    } catch {
      setError('Не вдалося видалити фото.');
    }
  }

  async function handleSetPrimary(imgId: number) {
    try {
      await localApi.setPrimaryImage(listingId, imgId);
      update(images.map(i => ({ ...i, is_primary: i.id === imgId })));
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
                  onClick={() => handleDelete(img.id)}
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
