'use client';
import { useState } from 'react';
import { servicesApi } from '@/api/services';
import { FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import { apiErrorText } from '@/lib/captcha';
import { API_URL } from '@/lib/config';
import { MAX_REQUEST_PHOTOS, type RequestPhoto } from '@/lib/services';

const THUMB_CLASS = 'size-20 rounded-lg bg-secondary object-cover';

/** Private files: a plain <img> sends the session cookie, the image optimiser of Next would not. */
export function PhotoStrip({ photos, onRemove }: { photos: RequestPhoto[]; onRemove?: (id: number) => void }) {
  if (photos.length === 0) return null;
  return (
    <ul className="flex flex-wrap gap-2">
      {photos.map((photo, index) => (
        <li key={photo.id} className="space-y-1">
          <a href={`${API_URL}${photo.url}`} target="_blank" rel="noopener">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={`${API_URL}${photo.thumbnail_url}`} alt={`Фото ${index + 1}`} className={THUMB_CLASS} />
          </a>
          {onRemove && (
            <Button type="button" size="sm" variant="outline" aria-label={`Видалити фото ${index + 1}`}
              onClick={() => onRemove(photo.id)}>
              Видалити
            </Button>
          )}
        </li>
      ))}
    </ul>
  );
}

/** The client's own photos of an open request: add one at a time, remove any. */
export default function RequestPhotoEditor({ requestId, photos, onChange }: {
  requestId: number;
  photos: RequestPhoto[];
  onChange: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError('');
    try {
      await action();
      onChange();
    } catch (e) {
      setError(apiErrorText(e, 'Не вдалося зберегти фото.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2">
      <PhotoStrip photos={photos} onRemove={id => run(() => servicesApi.deleteRequestPhoto(id))} />
      {photos.length < MAX_REQUEST_PHOTOS && (
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Додати фото (до {MAX_REQUEST_PHOTOS})</span>
          <input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} className="text-sm"
            onChange={e => {
              const file = e.target.files?.[0];
              e.target.value = '';
              if (file) void run(() => servicesApi.addRequestPhoto(requestId, file));
            }} />
        </label>
      )}
      <p className="text-xs text-muted-foreground">
        Фото бачать майстри, яким видно заявку. Не знімайте документи, номерні знаки та обличчя.
      </p>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
