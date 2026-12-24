'use client';
import { useEffect, useState } from 'react';
import { getMessagingSettings, setMessagingSettings, type DirectAudience } from '@/api/messages';
import { getErrorMessage } from '@/lib/errors';
import { useSiteConfig } from '@/lib/use-site-config';

const OPTIONS: { value: DirectAudience; label: string }[] = [
  { value: 'everyone', label: 'Усі зареєстровані користувачі' },
  { value: 'related', label: 'Лише щодо моїх оголошень і заявок' },
];

/** «Хто може мені писати» (9.71); зберігається одразу після вибору. */
export default function DirectAudienceSetting() {
  const config = useSiteConfig();
  const enabled = Boolean(config?.direct_messages_enabled
    && (config.services_enabled || (config.c2c_enabled && config.c2c_public_posting_enabled)));
  // undefined — ще завантажується; null — нічого не обрано, діють значення за замовчуванням.
  const [value, setValue] = useState<DirectAudience | null | undefined>(undefined);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (!enabled) return;
    getMessagingSettings()
      .then(data => setValue(data.direct_messages))
      .catch(err => setStatus({ ok: false, text: getErrorMessage(err) }));
  }, [enabled]);

  if (!enabled) return null;

  const choose = async (next: DirectAudience) => {
    const previous = value;
    setValue(next);
    setStatus(null);
    try {
      await setMessagingSettings(next);
      setStatus({ ok: true, text: 'Зміни збережено' });
    } catch (err) {
      setValue(previous);
      setStatus({ ok: false, text: getErrorMessage(err) });
    }
  };

  return (
    <fieldset className="mt-6 rounded-2xl border border-border bg-card p-6">
      <legend className="sr-only">Хто може мені писати</legend>
      <p aria-hidden="true" className="mb-1 text-lg font-medium text-foreground">Хто може мені писати</p>
      <p className="mb-2 text-sm text-muted-foreground">
        Стосується нових особистих повідомлень. Уже розпочаті діалоги не змінюються.
      </p>
      {value === null && (
        <p className="mb-2 text-sm text-muted-foreground">
          Поки ви не обрали: майстрам і дилерам можна писати, приватним продавцям — ні.
        </p>
      )}
      {OPTIONS.map(option => (
        <label key={option.value} className="flex min-h-11 items-center gap-3 text-sm text-foreground">
          <input type="radio" name="direct-audience" className="size-4" checked={value === option.value}
            disabled={value === undefined} onChange={() => void choose(option.value)} />
          {option.label}
        </label>
      ))}
      {status && (
        <p role={status.ok ? 'status' : 'alert'} className={`text-sm ${status.ok ? 'text-success' : 'text-destructive'}`}>
          {status.text}
        </p>
      )}
    </fieldset>
  );
}
