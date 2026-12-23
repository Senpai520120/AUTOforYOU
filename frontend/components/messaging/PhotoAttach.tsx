'use client';
import { useEffect, useRef, useState } from 'react';
import { ImagePlus, X } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';
import { Button } from '@/components/shadcn/button';
import type { PhotoLimits } from '@/lib/types';

/** Why `added` cannot join the chosen photos; the server checks the same and is the last word. */
function refusal(chosen: File[], added: File[], limits: PhotoLimits): string {
  if (chosen.length + added.length > limits.max_count) return `Не більше ${limits.max_count} фото в одному повідомленні.`;
  if (added.some(file => !limits.allowed_types.includes(file.type))) return 'Підходять лише фото JPEG, PNG або WEBP.';
  if (added.some(file => file.size > limits.max_size_mb * 1024 * 1024)) return `Фото завелике: максимум ${limits.max_size_mb} МБ.`;
  const total = [...chosen, ...added].reduce((sum, file) => sum + file.size, 0);
  if (total > limits.max_total_mb * 1024 * 1024) return `Фото разом завеликі: максимум ${limits.max_total_mb} МБ в одному повідомленні.`;
  return '';
}

function Preview({ file, onRemove }: { file: File; onRemove: () => void }) {
  const image = useRef<HTMLImageElement>(null);
  useEffect(() => {
    const url = URL.createObjectURL(file);
    if (image.current) image.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [file]);
  return (
    <li className="relative">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img ref={image} alt={file.name} width={64} height={64} className="size-16 rounded-lg border border-border object-cover" />
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Прибрати фото ${file.name}`}
        className="absolute -right-2 -top-2 flex size-6 items-center justify-center rounded-full border border-border bg-card text-foreground hover:text-destructive"
      >
        <X className="size-4" strokeWidth={ICON_STROKE} aria-hidden="true" />
      </button>
    </li>
  );
}

interface Props {
  photos: File[];
  limits: PhotoLimits;
  disabled: boolean;
  onChange: (photos: File[]) => void;
}

/** 9.14: the button that attaches photos to a message and the ones waiting to be sent. */
export default function PhotoAttach({ photos, limits, disabled, onChange }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState('');

  const add = (files: File[]) => {
    const reason = refusal(photos, files, limits);
    setError(reason);
    if (!reason) onChange([...photos, ...files]);
  };

  return (
    <div>
      <input
        ref={input}
        type="file"
        aria-label="Фото до повідомлення"
        accept={limits.allowed_types.join(',')}
        multiple
        className="hidden"
        onChange={e => {
          add(Array.from(e.target.files ?? []));
          e.target.value = '';  // the same file can be chosen again after removing it
        }}
      />
      {photos.length > 0 && (
        <ul aria-label="Фото, що буде надіслано" className="mb-2 flex flex-wrap gap-3 pt-2">
          {photos.map((file, index) => (
            <Preview
              key={`${file.name}-${file.lastModified}-${index}`}
              file={file}
              onRemove={() => { setError(''); onChange(photos.filter((_, i) => i !== index)); }}
            />
          ))}
        </ul>
      )}
      {error && <p role="alert" className="mb-1 text-xs text-destructive">{error}</p>}
      <Button type="button" variant="ghost" size="sm" disabled={disabled} onClick={() => input.current?.click()}>
        <ImagePlus strokeWidth={ICON_STROKE} aria-hidden="true" />
        Додати фото
      </Button>
    </div>
  );
}
