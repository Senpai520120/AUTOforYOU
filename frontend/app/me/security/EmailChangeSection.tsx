'use client';
import { useCallback, useEffect, useState } from 'react';
import { ApiError, apiDelete, apiGet, apiPost } from '@/api/client';
import { apiErrorText } from '@/lib/captcha';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Label } from '@/components/shadcn/label';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

const PATH = '/api/v1/auth/me/email/';

interface EmailChangeState {
  pending: { new_email: string; expires_at: string } | null;
  has_password: boolean;
}

export function EmailChangeSection({ email }: { email: string }) {
  const [state, setState] = useState<EmailChangeState | null>(null);
  const [newEmail, setNewEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [sent, setSent] = useState('');
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => apiGet<EmailChangeState>(PATH).then(setState), []);
  useEffect(() => {
    load().catch(() => setError('Не вдалося завантажити дані.'));
  }, [load]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true); setError(''); setSent('');
    try {
      const { detail } = await apiPost<{ detail: string }>(PATH, { new_email: newEmail, password });
      setSent(detail);
      setNewEmail(''); setPassword('');
      await load();
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setError(TOO_MANY_ATTEMPTS);
      else setError(apiErrorText(err, 'Не вдалося надіслати лист. Спробуйте пізніше.'));
    } finally {
      setSaving(false);
    }
  };

  const drop = async () => {
    setError(''); setSent('');
    try {
      await apiDelete(PATH);
      await load();
    } catch {
      setError('Не вдалося скасувати запит. Спробуйте ще раз.');
    }
  };

  return (
    <section aria-labelledby="email-change-title" className="bg-card border border-border rounded-2xl p-6 mb-6">
      <h2 id="email-change-title" className="text-lg font-medium text-foreground mb-2">Зміна email</h2>
      <p className="text-sm text-muted-foreground mb-4 break-words">Зараз: {email}</p>
      {state?.pending && (
        <div className="mb-4 rounded-lg border border-border p-3">
          <p className="text-sm text-foreground break-words">
            Очікує підтвердження: {state.pending.new_email}. Перейдіть за посиланням із листа.
          </p>
          <Button type="button" variant="outline" size="sm" className="mt-2" onClick={drop}>Скасувати запит</Button>
        </div>
      )}
      {state && !state.has_password ? (
        <p className="text-sm text-muted-foreground">
          Щоб змінити email, спочатку задайте пароль: «Забули пароль?» на сторінці входу.
        </p>
      ) : (
        <form method="post" onSubmit={submit} className="space-y-4">
          <div>
            <Label htmlFor="new-email" className="mb-1">Новий email</Label>
            <Input id="new-email" type="email" required autoComplete="email" value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)} />
          </div>
          <div>
            <Label htmlFor="email-password" className="mb-1">Пароль від акаунту</Label>
            <Input id="email-password" type="password" required autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} />
          </div>
          {error && <p role="alert" className="text-destructive text-sm">{error}</p>}
          {sent && <p role="status" className="text-success text-sm">{sent}</p>}
          <Button type="submit" disabled={saving}>{saving ? 'Надсилаємо...' : 'Змінити email'}</Button>
        </form>
      )}
    </section>
  );
}
