import type { FailedUpload } from '@/api/local';

export interface UploadProgress {
  done: number;
  total: number;
}

/** The queue of photos being sent, and the ones that did not get through. */
export default function PhotoUploadStatus({ progress, failed, onRetry }: {
  progress: UploadProgress | null; failed: FailedUpload[]; onRetry: (files: File[]) => void;
}) {
  if (progress) {
    const label = `Завантажено фото: ${progress.done} з ${progress.total}`;
    return (
      <div className="text-xs text-muted-foreground">
        <p>{label}</p>
        <progress className="w-full accent-link" max={progress.total} value={progress.done} aria-label={label} />
      </div>
    );
  }
  if (!failed.length) return null;
  return (
    <div role="alert" className="text-left text-xs text-destructive bg-destructive/10 border border-destructive/40 rounded-lg px-3 py-2">
      <p className="font-medium">Не всі фото завантажились:</p>
      <ul className="break-words">
        {failed.map(({ file, reason }, i) => <li key={i}>«{file.name}»: {reason}</li>)}
      </ul>
      <button type="button" onClick={() => onRetry(failed.map(f => f.file))} className="min-h-11 underline font-medium">
        Повторити завантаження
      </button>
    </div>
  );
}
