'use client';
import { useState } from 'react';
import { localApi, type ReadAd } from '@/api/local';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import { isEmailNotVerified } from '@/lib/email-verify';
import { ApiError, firstDataMessage, getErrorMessage } from '@/lib/errors';
import { FIELD_CLASS } from './field-classes';

export type ImportedAd = Pick<ReadAd, 'answers' | 'missing' | 'contacts_removed'> & { files: File[]; lostPhotos: number };

/** Photos come through the site one request each; a few at a time keep its workers free for others. */
const PHOTOS_AT_ONCE = 2;
/** The site downloads a few pictures at a time for everybody: a busy answer means «ask again». */
const BUSY_RETRIES = 4;
const BUSY_PAUSE_MS = 2000;
const TEXT_MAX = 4096;

/** 400 and 403 of these requests name the reason themselves. */
function failureText(err: unknown): string {
  if (err instanceof ApiError && [400, 403].includes(err.status)) return firstDataMessage(err.data) ?? getErrorMessage(err);
  return getErrorMessage(err);
}

async function loadPhoto(token: string): Promise<Blob> {
  for (let attempt = 0; ; attempt++) {
    try {
      return await localApi.importedPhoto(token);
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 429) || attempt === BUSY_RETRIES) throw err;
      await new Promise(resolve => setTimeout(resolve, BUSY_PAUSE_MS));
    }
  }
}

/** In the order of the ad; a photo that did not come is left out, the seller adds it by hand. */
async function loadPhotos(tokens: string[], onProgress: (done: number) => void): Promise<File[]> {
  const files: File[] = [];
  for (let start = 0; start < tokens.length; start += PHOTOS_AT_ONCE) {
    const loaded = await Promise.allSettled(tokens.slice(start, start + PHOTOS_AT_ONCE).map(loadPhoto));
    loaded.forEach((photo, i) => {
      if (photo.status === 'fulfilled') files.push(new File([photo.value], `photo-${start + i + 1}.jpg`, { type: 'image/jpeg' }));
    });
    onProgress(Math.min(start + PHOTOS_AT_ONCE, tokens.length));
  }
  return files;
}

/** 9.46: the dealer's own post or page, or its text, becomes the filled form of a new ad. */
export default function LinkImport({ onRead }: { onRead: (ad: ImportedAd) => void }) {
  const [url, setUrl] = useState('');
  const [text, setText] = useState('');
  const [isOwn, setIsOwn] = useState(false);
  const [progress, setProgress] = useState('');
  const [error, setError] = useState<unknown>(null);

  async function read() {
    setError(null);
    setProgress('Читаємо оголошення…');
    try {
      const { photos, ...ad } = await localApi.readAd({ url: url.trim(), text: text.trim(), is_own: isOwn });
      const files = await loadPhotos(photos, done => setProgress(`Завантажуємо фото: ${done} з ${photos.length}`));
      onRead({ ...ad, files, lostPhotos: photos.length - files.length });
    } catch (err) {
      setError(err);
      setProgress('');
    }
  }

  return (
    <section aria-labelledby="link-import-title" className="mb-10 space-y-4 border-b border-border pb-8">
      <h2 id="link-import-title" className="text-lg font-medium text-foreground">Одне авто за посиланням</h2>
      <p className="text-sm text-foreground">
        Уже виклали авто у своєму Telegram-каналі чи на своєму сайті? Дайте посилання, і ми заповнимо оголошення: дані,
        опис і фото. Ви все перевірите перед відправленням.
      </p>
      <form method="post" aria-labelledby="link-import-title" className="space-y-4" onSubmit={event => { event.preventDefault(); void read(); }}>
        <div className="space-y-1">
          <label htmlFor="link-import-url" className="block text-sm font-medium text-foreground">Посилання на ваше оголошення</label>
          <Input id="link-import-url" type="text" inputMode="url" required={!text.trim()} maxLength={1000} autoComplete="off"
            autoCapitalize="none" autoCorrect="off" spellCheck={false} placeholder="https://t.me/ваш_канал/123"
            aria-describedby="link-import-hint" value={url} onChange={event => setUrl(event.target.value)} />
          <p id="link-import-hint" className="text-xs text-muted-foreground">
            Допис публічного каналу або сторінка авто на вашому сайті. Instagram і Facebook читати дописи не дозволяють:
            для них вставте текст нижче.
          </p>
        </div>
        <div className="space-y-1">
          <label htmlFor="link-import-text" className="block text-sm font-medium text-foreground">Або текст оголошення</label>
          <textarea id="link-import-text" rows={4} maxLength={TEXT_MAX} className={FIELD_CLASS} disabled={!!url.trim()}
            placeholder="Skoda Octavia 2016, 2.0 дизель, автомат, 180 тис км, 12500$, Київ"
            value={text} onChange={event => setText(event.target.value)} />
        </div>
        <label className="flex cursor-pointer items-start gap-3 text-sm text-foreground">
          <input type="checkbox" required className="mt-0.5 h-4 w-4 rounded border-input" checked={isOwn}
            onChange={event => setIsOwn(event.target.checked)} />
          <span>Це моє оголошення, текст і фото мої</span>
        </label>
        <Button type="submit" disabled={!!progress}>Заповнити оголошення</Button>
      </form>
      <p role="status" className="text-sm text-muted-foreground">{progress}</p>
      {error !== null && (isEmailNotVerified(error) ? <EmailNotVerified /> : (
        <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {failureText(error)}
        </p>
      ))}
    </section>
  );
}
