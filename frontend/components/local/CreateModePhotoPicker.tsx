'use client';
import { useEffect, useRef, useState } from 'react';
import type { LocalConfig } from '@/lib/types';
import { checkPhotos, photoHint } from './photo-limits';
import UndoDelete from './UndoDelete';

/** Preview of a file: the URL is created once per file and released on delete/unmount. */
function FileThumb({ file, alt }: { file: File; alt: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(file);
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  if (!url) return null;
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={url} alt={alt} width={160} height={160} className="object-cover w-full h-full" />;
}

/** The form keeps the files: this block goes away while the phone is being confirmed and must come back with them. */
export default function CreateModePhotoPicker({ config, files, onChange }: {
  config: LocalConfig; files: File[]; onChange: (files: File[]) => void;
}) {
  const [removed, setRemoved] = useState<{ file: File; index: number; key: number } | null>(null);
  const [error, setError] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  function handleChange(e: React.ChangeEvent<HTMLInputElement>) {
    const { accepted, error: checkError } = checkPhotos(Array.from(e.target.files ?? []), config, files.length);
    setError(checkError);
    onChange([...files, ...accepted]);
    setRemoved(null); // the freed place may be taken, so the undo could exceed the limit
    e.target.value = '';
  }

  function remove(index: number) {
    setRemoved(prev => ({ file: files[index], index, key: (prev?.key ?? 0) + 1 }));
    onChange(files.filter((_, i) => i !== index));
  }

  function undo() {
    if (!removed) return;
    onChange(files.toSpliced(removed.index, 0, removed.file));
    setRemoved(null);
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={files.length >= config.max_photos}
          className="text-sm bg-link/10 hover:bg-link/20 disabled:opacity-50 text-link border border-link/30 rounded-lg px-3 py-1.5 transition-colors"
        >
          + Вибрати фото
        </button>
        <span className="text-xs text-muted-foreground">{photoHint(config, files.length)}</span>
        <input ref={inputRef} type="file" accept={config.allowed_types.join(',')} multiple className="hidden" onChange={handleChange} />
      </div>
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
      <UndoDelete itemKey={removed?.key ?? null} onUndo={undo} />
      {files.length > 0 && (
        <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
          {files.map((f, i) => (
            <div key={i} className="relative group aspect-square rounded-lg overflow-hidden border border-border bg-muted">
              <FileThumb file={f} alt={`Фото ${i + 1} з ${files.length}`} />
              {i === 0 && (
                <span className="absolute top-1 left-1 bg-primary text-primary-foreground text-[10px] font-medium px-1.5 py-0.5 rounded">Головне</span>
              )}
              <button
                type="button"
                onClick={() => remove(i)}
                className="absolute top-1 right-1 bg-card/90 hover:bg-card text-destructive text-xs font-medium w-8 h-8 rounded-full flex items-center justify-center opacity-100 sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100 transition-opacity"
                aria-label={`Видалити фото ${i + 1}`}
              >
                ✕
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
