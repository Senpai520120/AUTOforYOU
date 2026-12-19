'use client';
import { useRequireAuth } from '@/lib/use-require-auth';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { ApiError, apiFetch } from '@/api/client';
import LoadingState from '@/components/ui/LoadingState';
import { CircleCheck, Link2 } from 'lucide-react';

interface LinkTokenResponse {
  configured: boolean;
  bot_username: string | null;
  token: string | null;
  expires_at: string | null;
  link: string | null;
  note: string | null;
}

// Термін дії посилання: з expires_at відповіді API, а не константа на фронті. «HH:MM» за київським часом.
function validUntil(expiresAt: string | null): string | null {
  if (!expiresAt) return null;
  const d = new Date(expiresAt);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleTimeString('uk-UA', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Kyiv' });
}

export default function TelegramPage() {
  const { user, loading, refreshUser } = useRequireAuth();
  const router = useRouter();

  const [generating, setGenerating] = useState(false);
  const [link, setLink] = useState<string | null>(null);
  const [botUsername, setBotUsername] = useState<string | null>(null);
  const [until, setUntil] = useState<string | null>(null);
  const [notConfigured, setNotConfigured] = useState(false);
  const [unlinking, setUnlinking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (loading || !user) return <LoadingState />;

  const isLinked = !!user.telegram_id;

  async function handleGenerateLink() {
    setError(null);
    setNotConfigured(false);
    setGenerating(true);
    try {
      const data = await apiFetch<LinkTokenResponse>('/api/v1/telegram/link-token/', { method: 'POST' });
      if (!data.configured || !data.link) {
        setLink(null);
        setNotConfigured(true);
        return;
      }
      setLink(data.link);
      setBotUsername(data.bot_username);
      setUntil(validUntil(data.expires_at));
    } catch (e) {
      const status = e instanceof ApiError ? e.status : undefined;
      setError(
        status === 429
          ? 'Забагато запитів. Спробуйте за годину.'
          : 'Не вдалося отримати посилання. Спробуйте ще раз.',
      );
    } finally {
      setGenerating(false);
    }
  }

  async function handleUnlink() {
    setError(null);
    setUnlinking(true);
    try {
      await apiFetch('/api/v1/telegram/link/', { method: 'DELETE' });
      await refreshUser();
      setLink(null);
    } catch {
      setError('Не вдалося відв\'язати Telegram. Спробуйте ще раз.');
    } finally {
      setUnlinking(false);
    }
  }

  return (
    <div className="max-w-lg mx-auto">
      <button onClick={() => router.back()} className="text-muted-foreground hover:text-foreground text-sm mb-4 flex items-center gap-1">
        ← Назад
      </button>

      <div className="bg-card border border-border rounded-2xl p-6">
        <h1 className="text-xl font-medium text-foreground mb-1">Telegram</h1>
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
            <button
              onClick={handleUnlink}
              disabled={unlinking}
              className="w-full border border-input hover:border-destructive/40 hover:text-destructive text-muted-foreground py-2.5 rounded-xl text-sm transition-colors disabled:opacity-50"
            >
              {unlinking ? 'Відв\'язуємо…' : 'Відв\'язати Telegram'}
            </button>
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

            {link ? (
              <div className="space-y-3">
                <p className="text-sm text-muted-foreground">Натисніть кнопку нижче, щоб відкрити бота і завершити прив'язку:</p>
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
                  onClick={handleGenerateLink}
                  className="w-full text-sm text-muted-foreground hover:text-foreground underline"
                >
                  Отримати нове посилання
                </button>
              </div>
            ) : (
              <button
                onClick={handleGenerateLink}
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
