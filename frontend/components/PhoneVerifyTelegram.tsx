'use client';
/**
 * Phone confirmation via Telegram (task 4.10): a one-time link to the bot → «Поділитися контактом».
 *
 * The number is accepted only from one's own contact (the bot checks it). After the bot's reply the user
 * presses
 * «Перевірити» — the profile is re-read, and the parent component shows the form itself.
 */
import { useState, type FormEvent } from 'react';
import { passwordRefusal, telegramApi } from '@/api/telegram';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Label } from '@/components/shadcn/label';
import FieldError from '@/components/ui/FieldError';
import { ApiError, firstDataMessage } from '@/lib/errors';

/** Text for a refused link when the reason is not the password itself. */
export function linkErrorText(err: unknown, fallback = 'Не вдалося отримати посилання. Спробуйте ще раз.'): string {
  const status = err instanceof ApiError ? err.status : undefined;
  if (status === 429) return 'Забагато запитів. Спробуйте за годину.';
  const reason = status === 400 ? firstDataMessage((err as ApiError).data) : null;
  return reason ?? fallback;
}

interface PasswordFormProps {
  /** The server's answer to the password; empty while none has been sent. */
  error: string;
  busy: boolean;
  hint?: string;
  submitLabel?: string;
  onSubmit: (password: string) => void;
}

/** The password the server wants before it gives a link or unlinks the chat. */
export function TelegramPasswordForm({
  error, busy, onSubmit, submitLabel = 'Продовжити',
  hint = 'Підтвердіть, що це ви: Telegram отримає доступ до сповіщень акаунту.',
}: PasswordFormProps) {
  const [password, setPassword] = useState('');

  function submit(e: FormEvent) {
    e.preventDefault();
    onSubmit(password);
  }

  return (
    <form method="post" onSubmit={submit} className="space-y-3">
      <div>
        <Label htmlFor="telegram-password" className="mb-1">Пароль від акаунту</Label>
        <Input id="telegram-password" name="password" type="password" autoComplete="current-password" required
          enterKeyHint="done" value={password} onChange={e => setPassword(e.target.value)}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? 'telegram-password-hint telegram-password-error' : 'telegram-password-hint'} />
        <p id="telegram-password-hint" className="mt-1.5 text-sm text-muted-foreground">
          {hint}
        </p>
        <FieldError id="telegram-password-error" text={error} />
      </div>
      <Button type="submit" className="min-h-11" disabled={busy}>{submitLabel}</Button>
    </form>
  );
}

export default function PhoneVerifyTelegram({ onCheck }: { onCheck: () => Promise<void> }) {
  const [link, setLink] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [passwordError, setPasswordError] = useState<string | null>(null); // null: no password is asked for

  async function getLink(password?: string) {
    setBusy(true);
    setMessage('');
    try {
      const data = await telegramApi.link(password);
      setPasswordError(null);
      if (!data.configured || !data.link) {
        setMessage('Підтвердження через Telegram тимчасово недоступне. Спробуйте пізніше.');
        return;
      }
      setLink(data.link);
    } catch (e) {
      const refusal = passwordRefusal(e);
      if (refusal === null) setMessage(linkErrorText(e));
      else setPasswordError(password === undefined ? '' : refusal);
    } finally {
      setBusy(false);
    }
  }

  async function check() {
    setBusy(true);
    setMessage('');
    try {
      await onCheck();
      setMessage('Телефон ще не підтверджено. Поділіться контактом у боті й спробуйте ще раз.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="phone-verify-title" className="max-w-xl rounded-xl border border-warning bg-warning/15 p-5 space-y-3">
      <h2 id="phone-verify-title" className="text-lg font-medium text-foreground">Підтвердіть телефон</h2>
      <p className="text-sm text-foreground">
        Подавати оголошення можуть лише користувачі з підтвердженим телефоном — це захищає покупців від шахраїв.
        Відкрийте нашого бота в Telegram і натисніть «Поділитися контактом».
      </p>
      {passwordError !== null ? (
        <TelegramPasswordForm error={passwordError} busy={busy} onSubmit={getLink} />
      ) : !link ? (
        <button type="button" onClick={() => getLink()} disabled={busy}
          className="rounded-lg bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-60">
          Підтвердити через Telegram
        </button>
      ) : (
        <div className="flex flex-wrap gap-2">
          <a href={link} target="_blank" rel="noopener noreferrer"
            className="rounded-lg bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground hover:bg-primary/90">
            Відкрити бота в Telegram
          </a>
          <button type="button" onClick={check} disabled={busy}
            className="rounded-lg border border-input bg-card px-4 py-2.5 text-sm font-medium text-foreground hover:bg-muted disabled:opacity-60">
            Я поділився контактом — перевірити
          </button>
        </div>
      )}
      {message && <p role="status" className="text-sm text-foreground">{message}</p>}
    </section>
  );
}
