'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { ApiError, apiPost } from '@/api/client';
import { meApi } from '@/api/me';
import { useRequireAuth } from '@/lib/use-require-auth';
import { setFlash } from '@/lib/deletion';
import { clearListingDrafts } from '@/lib/consent';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import { formatDate } from '@/lib/format';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';
import { confirmErrorText } from '@/lib/social-login';

/** 9.94: Telegram sends back here when it did not confirm the deletion. */
function ConfirmationRefusal() {
  const text = confirmErrorText(useSearchParams().get('auth_error'));
  return text ? <p role="alert" className="text-destructive text-sm mb-2">{text}</p> : null;
}

export default function MyDataPage() {
  const { user, loading, refreshUser } = useRequireAuth();
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');
  const [password, setPassword] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState('');
  const [cancelError, setCancelError] = useState('');

  if (loading || !user) return null;

  const download = async () => {
    setExporting(true); setExportError('');
    try {
      await meApi.exportData();
    } catch (err) {
      setExportError(err instanceof ApiError && err.status === 429
        ? 'Вивантаження доступне кілька разів на добу. Спробуйте пізніше.'
        : 'Не вдалося завантажити дані. Спробуйте пізніше.');
    } finally {
      setExporting(false);
    }
  };

  // No password to ask for: the deletion is confirmed in Telegram (9.94).
  const viaTelegram = Boolean(user.telegram_confirmation);
  const ready = confirmed && (viaTelegram || Boolean(password));

  const remove = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    setDeleting(true); setDeleteError('');
    try {
      if (viaTelegram) {
        const { redirect_url } = await apiPost<{ redirect_url: string }>('/api/v1/auth/me/delete/telegram/');
        window.location.assign(redirect_url);
        setDeleting(false); // the browser's Back may restore this page
        return;
      }
      const { deletion_scheduled_for } = await meApi.deleteAccount(password);
      clearListingDrafts();
      setFlash(
        `Видалення акаунта заплановано на ${formatDate(deletion_scheduled_for)}. `
        + 'До цієї дати можна увійти й скасувати видалення.',
      );
      // The server has already revoked the sessions and deleted the cookie: a full reload clears the tab's data.
      window.location.assign('/');
    } catch (err) {
      if (err instanceof ApiError && err.status === 400) {
        const pwd = (err.data as { password?: unknown } | null)?.password;
        setDeleteError(Array.isArray(pwd) ? String(pwd[0]) : (err.message || 'Не вдалося видалити акаунт.'));
      } else if (err instanceof ApiError && err.status === 429) {
        setDeleteError(TOO_MANY_ATTEMPTS);
      } else {
        setDeleteError('Не вдалося видалити акаунт. Спробуйте пізніше.');
      }
      setDeleting(false);
    }
  };

  const cancel = async () => {
    setCancelError('');
    try {
      await meApi.cancelDeletion();
      await refreshUser();
    } catch {
      setCancelError('Не вдалося скасувати видалення. Спробуйте ще раз.');
    }
  };

  const scheduled = user.deletion_scheduled_for;
  return (
    <div className="max-w-2xl mx-auto">
      <CabinetBackLink />
      <h1 className="text-2xl font-medium text-foreground mt-2 mb-6">Мої дані</h1>

      <section className="bg-card border border-border rounded-2xl p-6 mb-6">
        <h2 className="text-lg font-medium text-foreground mb-2">Копія моїх даних</h2>
        <p className="text-sm text-muted-foreground mb-4">
          Файл JSON з профілем, оголошеннями, заявками, розрахунками, перепискою, угодами, платежами
          та журналом ваших згод. Інших користувачів у файлі видно лише за відображуваним ім&apos;ям.
        </p>
        <p className="text-sm text-muted-foreground mb-4">
          Робочі нотатки менеджера до заявки у файл не входять; щоб дізнатися про них,{' '}
          <Link href="/contacts" className="text-link underline">напишіть нам</Link>.
        </p>
        {exportError && <p role="alert" className="text-destructive text-sm mb-2">{exportError}</p>}
        <button type="button" onClick={download} disabled={exporting}
          className="bg-primary hover:bg-primary/90 text-primary-foreground font-medium px-5 py-2.5 rounded-xl disabled:opacity-60 transition-colors">
          {exporting ? 'Готуємо файл...' : 'Завантажити мої дані'}
        </button>
      </section>

      <section className="bg-card border border-destructive/40 rounded-2xl p-6">
        <h2 className="text-lg font-medium text-foreground mb-2">Видалити акаунт</h2>
        <ConfirmationRefusal />
        {scheduled ? (
          <div data-testid="deletion-scheduled">
            <p className="text-sm text-foreground mb-4">
              Акаунт буде видалено {formatDate(scheduled)}. Зняті оголошення лишаються знятими —
              після скасування опублікуйте їх знову.
            </p>
            {cancelError && <p role="alert" className="text-destructive text-sm mb-2">{cancelError}</p>}
            <button type="button" onClick={cancel}
              className="bg-primary hover:bg-primary/90 text-primary-foreground font-medium px-5 py-2.5 rounded-xl transition-colors">
              Скасувати видалення
            </button>
          </div>
        ) : !viaTelegram && user.has_password === false ? (
          !user.email ? (
            <p className="text-sm text-muted-foreground">
              Зараз видалити акаунт тут не можна. <Link href="/contacts" className="text-link underline">Напишіть нам</Link>.
            </p>
          ) : (
          <p className="text-sm text-muted-foreground">
            У вашого акаунта ще немає пароля, а без нього видалення не підтвердити. Задайте пароль за листом:{' '}
            <Link href="/password-reset" className="text-link underline">«Забули пароль?»</Link>. Після цього вхід через
            Google і Telegram буде відключено, а всі пристрої виведено з акаунта. Увійдіть із новим паролем і
            поверніться сюди.
          </p>
          )
        ) : (
          <form method="post" onSubmit={remove} className="space-y-4">
            <p className="text-sm text-muted-foreground">
              Оголошення одразу знімаються з публікації, усі пристрої виходять з акаунта. Протягом
              періоду скасування видалення можна скасувати. Після нього ім&apos;я, телефон і email
              стираються, угоди й платежі зберігаються у знеособленому вигляді.
            </p>
            {!viaTelegram && (
              <div>
                <label htmlFor="delete-password" className="block text-sm font-medium text-foreground mb-1">Пароль</label>
                <input id="delete-password" type="password" autoComplete="current-password"
                  className="w-full border border-input rounded-lg px-3 py-2"
                  value={password} onChange={(e) => setPassword(e.target.value)} />
              </div>
            )}
            <label className="flex items-start gap-2 text-sm text-foreground">
              <input type="checkbox" className="mt-1" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
              <span>Я розумію, що після періоду скасування дані не повернути</span>
            </label>
            {deleteError && <p role="alert" data-testid="delete-error" className="text-destructive text-sm">{deleteError}</p>}
            <button type="submit" disabled={!ready || deleting}
              className="bg-destructive hover:bg-destructive/90 text-destructive-foreground font-medium px-5 py-2.5 rounded-xl disabled:opacity-50 transition-colors">
              {deleting ? 'Видаляємо...' : viaTelegram ? 'Підтвердити через Telegram' : 'Видалити акаунт'}
            </button>
          </form>
        )}
      </section>
    </div>
  );
}
