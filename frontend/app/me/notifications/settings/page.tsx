'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { getNotificationSettings, patchNotificationSettings } from '@/api/notifications';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import { getErrorMessage } from '@/lib/errors';
import { useRequireAuth } from '@/lib/use-require-auth';
import type { NotificationChannel, NotificationGroup, NotificationSettings } from '@/lib/types';

const GROUP_LABELS: Record<NotificationGroup, { title: string; hint: string }> = {
  messages: { title: 'Повідомлення', hint: 'Нові повідомлення від покупців і продавців.' },
  my_ads: { title: 'Мої оголошення', hint: 'Публікація, строк дії, угоди та відгуки.' },
  requests: { title: 'Заявки та пропозиції', hint: 'Заявки на пригон і до майстрів, відгуки майстрів, записи на час.' },
  saved_searches: { title: 'Збережені пошуки', hint: 'Нові авто та лоти за вашими пошуками.' },
  favorites: { title: 'Ціни в обраному', hint: 'Зниження ціни та зникнення авто з обраного.' },
};

const CHANNEL_LABELS: Record<NotificationChannel, string> = { site: 'На сайті', telegram: 'Telegram', email: 'E-mail' };

type Change = Parameters<typeof patchNotificationSettings>[0];

const CARD = 'bg-card border border-border rounded-xl p-4';

export default function NotificationSettingsPage() {
  const { user, loading } = useRequireAuth();
  const [data, setData] = useState<NotificationSettings | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const queue = useRef<Promise<void>>(Promise.resolve());

  const load = useCallback(() => {
    setError(null);
    void getNotificationSettings().then(setData).catch(setError);
  }, []);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  // The choice is shown at once and saved in the order it was made; after a refusal the saved state comes back.
  const save = (change: Change) => {
    setSaved(false);
    setSaveError(null);
    setData(current => current && {
      ...current,
      groups: Object.fromEntries((Object.keys(current.groups) as NotificationGroup[]).map(
        group => [group, { ...current.groups[group], ...change.groups?.[group] }])) as NotificationSettings['groups'],
      quiet_hours: { ...current.quiet_hours, ...change.quiet_hours },
    });
    queue.current = queue.current
      .then(() => patchNotificationSettings(change))
      .then(() => setSaved(true))
      .catch(e => {
        setSaveError(getErrorMessage(e));
        load();
      });
  };

  if (loading || !user) return <LoadingState />;

  return (
    <div className="max-w-2xl mx-auto space-y-4">
      <div>
        <CabinetBackLink href="/me/notifications" label="Сповіщення" />
        <h1 className="text-2xl font-medium text-foreground">Налаштування сповіщень</h1>
      </div>

      {error ? (
        <ErrorState error={error} onRetry={load} />
      ) : !data ? (
        <LoadingState />
      ) : (
        <>
          {!data.telegram_linked && (
            <p className="text-sm text-muted-foreground">
              Щоб отримувати сповіщення в Telegram, <Link href="/me/telegram" className="text-link hover:underline">підключіть бота</Link>.
            </p>
          )}

          {!user.email && (
            <p className="text-sm text-muted-foreground">
              Листи не надходитимуть, доки ви не <Link href="/me/security" className="text-link hover:underline">додасте email</Link>.
            </p>
          )}

          {(Object.keys(GROUP_LABELS) as NotificationGroup[]).map(group => (
            <fieldset key={group} className={CARD}>
              <legend className="sr-only">{GROUP_LABELS[group].title}</legend>
              <div className="text-sm font-medium text-foreground" aria-hidden="true">{GROUP_LABELS[group].title}</div>
              <p className="text-xs text-muted-foreground mt-0.5">{GROUP_LABELS[group].hint}</p>
              <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1">
                {(Object.keys(data.groups[group]) as NotificationChannel[]).map(channel => (
                  <label key={channel} className="flex min-h-11 items-center gap-2 text-sm text-foreground">
                    <input
                      type="checkbox"
                      className="size-4"
                      checked={data.groups[group][channel] === true}
                      onChange={e => save({ groups: { [group]: { [channel]: e.target.checked } } })}
                    />
                    {CHANNEL_LABELS[channel]}
                  </label>
                ))}
              </div>
              {data.groups[group].email !== undefined && (
                <p className="text-xs text-muted-foreground mt-1">E-mail тут — лише нагадування про строк оголошення.</p>
              )}
            </fieldset>
          ))}

          <fieldset className={CARD}>
            <legend className="sr-only">Тихі години</legend>
            <div className="text-sm font-medium text-foreground" aria-hidden="true">Тихі години</div>
            <p className="text-xs text-muted-foreground mt-0.5">
              За київським часом. Нетермінові повідомлення в Telegram та листи зачекають до кінця тихих годин.
            </p>
            <label className="mt-2 flex min-h-11 items-center gap-2 text-sm text-foreground">
              <input
                type="checkbox"
                className="size-4"
                checked={data.quiet_hours.enabled}
                onChange={e => save({ quiet_hours: { enabled: e.target.checked } })}
              />
              Увімкнути тихі години
            </label>
            {data.quiet_hours.enabled && (
              <div className="mt-2 flex flex-wrap gap-4">
                {(['start', 'end'] as const).map(edge => (
                  <label key={edge} className="flex items-center gap-2 text-sm text-foreground">
                    {edge === 'start' ? 'З' : 'До'}
                    {/* Saved on leaving the field: typing a time fires a change for every digit. */}
                    <input
                      key={data.quiet_hours[edge]}
                      type="time"
                      required
                      defaultValue={data.quiet_hours[edge]}
                      onBlur={e => {
                        const value = e.target.value;
                        if (value && value !== data.quiet_hours[edge]) save({ quiet_hours: { [edge]: value } });
                      }}
                      className="rounded-lg border border-input bg-card px-2 py-1 text-base md:text-sm"
                    />
                  </label>
                ))}
              </div>
            )}
          </fieldset>

          {saveError && <p role="alert" className="text-sm text-destructive bg-destructive/10 border border-destructive/40 rounded-lg px-3 py-2">{saveError}</p>}
          <p role="status" className="text-xs text-muted-foreground">{saved ? 'Збережено.' : ''}</p>

          <div className={CARD}>
            <div className="text-sm font-medium text-foreground">Завжди увімкнено</div>
            <p className="text-xs text-muted-foreground mt-0.5">
              Листи та сповіщення про безпеку й ваші права вимкнути не можна: пароль, вхід, блокування,
              видалення акаунта, відхилення чи приховування оголошення, попередження модератора, платежі.
            </p>
            <p className="text-xs text-muted-foreground mt-1">Новини сервісу ми зараз не надсилаємо.</p>
          </div>
        </>
      )}
    </div>
  );
}
