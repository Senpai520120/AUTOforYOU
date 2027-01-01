'use client';
import { useRef, useState } from 'react';
import { CircleAlert } from 'lucide-react';
import { meApi } from '@/api/me';
import AvatarCropDialog from '@/components/profile/AvatarCropDialog';
import { Button } from '@/components/shadcn/button';
import Avatar from '@/components/ui/Avatar';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import { AVATAR_MAX_FILE_MB, AVATAR_TYPES, avatarFileError, avatarSizeError, ownDisplayName } from '@/lib/avatar';
import { ApiError, firstDataMessage } from '@/lib/errors';
import type { User } from '@/lib/types';
import { cn, ICON_STROKE } from '@/lib/utils';

const UNREADABLE = 'Не вдалося прочитати зображення. Оберіть інший файл.';

/** The text of a failed upload or removal. */
function failureText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return 'Забагато завантажень. Спробуйте пізніше.';
    if (error.status === 400) return firstDataMessage(error.data) ?? 'Не вдалося зберегти фото.';
  }
  return 'Не вдалося зберегти. Перевірте з’єднання і спробуйте ще раз.';
}

async function readImage(file: File): Promise<HTMLImageElement> {
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    return image;
  } finally {
    // The decoded picture stays drawable without its address.
    URL.revokeObjectURL(url);
  }
}

/** Downloaded before it is shown, so the old photo is not replaced by an empty circle. */
async function preload(url: string | null | undefined) {
  if (!url) return;
  const image = new Image();
  image.src = url;
  await image.decode().catch(() => {}); // the photo is saved; a failed preview must not report an error
}

export default function AvatarSettings({ user, onChanged }: { user: User; onChanged: () => Promise<void> }) {
  const [chosen, setChosen] = useState<HTMLImageElement | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [over, setOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const name = ownDisplayName(user);
  const photo = user.avatar_full_url;

  const choose = async (file: File | undefined) => {
    if (!file) return;
    setError(''); setStatus('');
    const wrong = avatarFileError(file);
    if (wrong) { setError(wrong); return; }
    try {
      const image = await readImage(file);
      const small = avatarSizeError({ width: image.naturalWidth, height: image.naturalHeight });
      if (small) setError(small);
      else setChosen(image);
    } catch {
      setError(UNREADABLE);
    }
  };

  const save = async (picture: Blob) => {
    try {
      const saved = await meApi.avatar.upload(picture);
      await preload(saved.avatar_full_url);
    } catch (err) {
      throw new Error(failureText(err));
    }
    await onChanged();
    setChosen(null);
    setStatus('Фото збережено.');
  };

  const remove = async () => {
    setRemoving(true); setError(''); setStatus('');
    try {
      await meApi.avatar.remove();
      await onChanged();
      setStatus('Фото видалено.');
    } catch (err) {
      setError(failureText(err));
    } finally {
      setRemoving(false);
      setConfirming(false);
    }
  };

  return (
    // The dialogs stand outside the section: inside it they would inherit its alignment and catch dropped files.
    <>
      <section
        aria-label="Фото профілю"
        data-testid="avatar-settings"
        onDragOver={(event) => {
          if (!event.dataTransfer.types.includes('Files')) return;
          event.preventDefault();
          setOver(true);
        }}
        onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false); }}
        onDrop={(event) => {
          event.preventDefault();
          setOver(false);
          void choose(event.dataTransfer.files[0]);
        }}
        className={cn('mb-4 flex flex-col items-center gap-4 rounded-2xl border border-border bg-card p-6 text-center sm:flex-row sm:text-left', over && 'border-ring bg-muted outline-2 outline-dashed outline-ring')}
      >
        <Avatar name={name} url={photo} size={112} eager alt={photo ? 'Ваше фото профілю' : 'Фото ще не додано'} />
        <div className="min-w-0">
          <p className="text-sm text-muted-foreground">
            Необов’язково. Його бачать там, де показано ваше ім’я: в оголошеннях і повідомленнях.
          </p>
          <div className="mt-3 flex flex-wrap justify-center gap-2 sm:justify-start">
            <Button type="button" variant="outline" onClick={() => inputRef.current?.click()}>
              {photo ? 'Змінити' : 'Додати фото'}
            </Button>
            {photo && (
              <Button type="button" variant="ghost" className="text-destructive hover:text-destructive" onClick={() => setConfirming(true)}>
                Видалити
              </Button>
            )}
          </div>
          <p className="mt-2 text-xs text-muted-foreground">
            JPEG, PNG або WebP до {AVATAR_MAX_FILE_MB} МБ, щонайменше 200×200.
            <span className="hidden pointer-fine:inline"> Файл можна перетягнути сюди.</span>
          </p>
          <input
            ref={inputRef}
            type="file"
            accept={AVATAR_TYPES.join(',')}
            data-testid="avatar-input"
            className="hidden"
            onChange={(event) => {
              void choose(event.target.files?.[0]);
              event.target.value = ''; // the same file may be chosen again after «Скасувати»
            }}
          />
          {error && (
            <p role="alert" className="mt-2 flex items-start gap-2 text-sm text-destructive">
              <CircleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
              {error}
            </p>
          )}
          <p role="status" className="mt-2 text-sm text-success empty:mt-0">{status}</p>
        </div>
      </section>
      {chosen && <AvatarCropDialog image={chosen} onSave={save} onCancel={() => setChosen(null)} />}
      <ConfirmDialog
        open={confirming}
        title="Видалити фото?"
        message="Замість нього буде перша літера імені."
        busy={removing}
        onConfirm={remove}
        onCancel={() => setConfirming(false)}
      />
    </>
  );
}
