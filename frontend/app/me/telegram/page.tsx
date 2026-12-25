'use client';
import { useRequireAuth } from '@/lib/use-require-auth';
import { useState } from 'react';
import { passwordRefusal, telegramApi } from '@/api/telegram';
import { linkErrorText, TelegramPasswordForm } from '@/components/PhoneVerifyTelegram';
import LoadingState from '@/components/ui/LoadingState';
import { CircleCheck, Link2 } from 'lucide-react';
import CabinetBackLink from '@/components/ui/CabinetBackLink';

// Термін дії посилання: з expires_at відповіді API, а не константа на фронті. «HH:MM» за київським часом.
function validUntil(expiresAt: string | null): string | null {
  if (!expiresAt) return null;
  const d = new Date(expiresAt);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleTimeString('uk-UA', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Kyiv' });
}

export default function TelegramPage() {
  const { user, loading, refreshUser } = useRequireAuth();

  const [generating, setGenerating] = useState(false);
  const [link, setLink] = useState<string | null>(null);
  const [botUsername, setBotUsername] = useState<string | null>(null);
  const [until, setUntil] = useState<string | null>(null);
  const [notConfigured, setNotConfigured] = useState(false);
  const [unlinking, setUnlinking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null); // null: no password is asked for

  if (loading || !user) return <LoadingState />;

  const isLinked = !!user.telegram_id;

  async function handleGenerateLink(password?: string) {
    setError(null);
    setNotConfigured(false);
    setGenerating(true);
    try {
      const data = await telegramApi.link(password);
      setPasswordError(null);
      if (!data.configured || !data.link) {
        setLink(null);
        setNotConfigured(true);
        return;
      }
      setLink(data.link);
      setBotUsername(data.bot_username);
      setUntil(validUntil(data.expires_at));
    } catch (e) {
      const refusal = passwordRefusal(e);
      if (refusal === null) setError(linkErrorText(e));
      else setPasswordError(password === undefined ? '' : refusal);
    } finally {
      setGenerating(false);
    }
  }

  async function handleUnlink(password: string) {
    setError(null);
    setUnlinking(true);
    try {
      await telegramApi.unlink(password);
      await refreshUser();
      setLink(null);
      setPasswordError(null);
    } catch (e) {
      const refusal = passwordRefusal(e);
      if (refusal === null) setError(linkErrorText(e, 'Не вдалося відв\'язати Telegram. Спробуйте ще раз.'));
      else setPasswordError(refusal);
    } finally {
      setUnlinking(false);
    }
  }

  return (
    <div className="max-w-lg mx-auto">
      <CabinetBackLink />
      <div className="bg-card border border-border rounded-2xl p-6">
        <h1 className="text-2xl font-medium text-foreground mb-1">Telegram</h1>
        <p className="text-sm text-muted-foreground mb-6">Отримуйте сповіщення про нові повідомлення, оголошення та угоди прямо в Telegram.</p>

        {/* 4.10: статус телефону — підтверджується контактом у боті після прив'язки */}
        <p role="status" data-testid="phone-status"
          className={`mb-4 text-sm rounded-lg px-4 py-2 ${user.phone_verified ? 'bg-success/10 text-success' : 'bg-warning/15 text-foreground'}`}>
          {user.phone_verified
            ? `Телефон підтверджено${user.verified_phone ? `: ${user.verified_phone}` : ''}`
            : 'Телефон не підтверджено: прив\'яжіть Telegram і в боті натисніть «Поділитися контактом».'}
        </p>

        {error && (
          <div className="bg-destructive/10 border border-destructive/40 text-destructive text-sm rounded-lg px-4 py-3 mb-4">
            {error}
          </div>
        )}

        {isLinked ? (
          <div className="space-y-4">
            <div className="flex items-center gap-3 bg-success/10 border border-success/40 rounded-xl px-4 py-3">
              <CircleCheck className="size-[18px] shrink-0 text-success" strokeWidth={1.5} aria-hidden="true" />
              <div>
                <p className="font-medium text-success">Telegram прив'язано</p>
                <p className="text-xs text-success">ID: {user.telegram_id}</p>
              </div>
            </div>
            {passwordError !== null ? (
              <TelegramPasswordForm error={passwordError} busy={unlinking} onSubmit={handleUnlink}
                submitLabel="Відв'язати" hint="Підтвердіть, що це ви. Сповіщення більше не надходитимуть у Telegram." />
            ) : (
              <button
                onClick={() => setPasswordError('')}
                className="min-h-11 w-full border border-input hover:border-destructive/40 hover:text-destructive text-muted-foreground py-2.5 rounded-xl text-sm transition-colors"
              >
                Відв&apos;язати Telegram
              </button>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex items-center gap-3 bg-muted border border-border rounded-xl px-4 py-3">
              <Link2 className="size-[18px] shrink-0 text-muted-foreground" strokeWidth={1.5} aria-hidden="true" />
              <p className="text-sm text-muted-foreground">Telegram ще не прив'язаний до вашого акаунту.</p>
            </div>

            {notConfigured && (
              <div className="bg-warning/15 border border-warning text-foreground text-sm rounded-lg px-4 py-3">
                Telegram-бот ще не налаштований, спробуйте пізніше.
              </div>
            )}

            {passwordError !== null ? (
              <TelegramPasswordForm error={passwordError} busy={generating} onSubmit={handleGenerateLink} />
            ) : link ? (
              <div className="space-y-3">
                <p className="text-sm text-muted-foreground">Натисніть кнопку нижче, щоб відкрити бота, і підтвердьте прив'язку кнопкою в чаті:</p>
                <a
                  href={link}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="block w-full text-center bg-primary hover:bg-primary text-primary-foreground font-medium py-3 rounded-xl transition-colors"
                >
                  Відкрити @{botUsername} у Telegram →
                </a>
                <p className="text-xs text-muted-foreground text-center">{until ? `Посилання діє до ${until}. ` : ''}Після прив'язки оновіть сторінку.</p>
                <button
                  onClick={() => handleGenerateLink()}
                  className="w-full text-sm text-muted-foreground hover:text-foreground underline"
                >
                  Отримати нове посилання
                </button>
              </div>
            ) : (
              <button
                onClick={() => handleGenerateLink()}
                disabled={generating}
                className="w-full bg-primary hover:bg-primary text-primary-foreground font-medium py-3 rounded-xl transition-colors disabled:opacity-50"
              >
                {generating ? 'Генеруємо посилання…' : 'Прив\'язати Telegram'}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
