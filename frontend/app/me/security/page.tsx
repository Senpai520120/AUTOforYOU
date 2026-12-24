'use client';
import { useState } from 'react';
import Link from 'next/link';
import { ApiError, apiPost } from '@/api/client';
import { useRequireAuth } from '@/lib/use-require-auth';
import { apiErrorText } from '@/lib/captcha';
import { EmailChangeSection } from './EmailChangeSection';
import { SessionsSection } from './SessionsSection';
import { SignInMethodsSection } from './SignInMethodsSection';

export default function SecurityPage() {
  const { user, loading, logoutAll } = useRequireAuth();
  const [oldPassword, setOldPassword] = useState('');
  const [password, setPassword] = useState('');
  const [password2, setPassword2] = useState('');
  const [error, setError] = useState('');
  const [done, setDone] = useState(false);
  const [saving, setSaving] = useState(false);
  const [hasSignInMethods, setHasSignInMethods] = useState(false);
  const [disconnectMethods, setDisconnectMethods] = useState(false);
  const [methodsVersion, setMethodsVersion] = useState(0);

  if (loading || !user) return null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true); setError(''); setDone(false);
    try {
      await apiPost('/api/v1/auth/password-change/', {
        old_password: oldPassword, new_password: password, new_password2: password2,
        disconnect_sign_in_methods: hasSignInMethods && disconnectMethods,
      });
      setDone(true);
      setDisconnectMethods(false);
      setMethodsVersion(version => version + 1);
      setOldPassword(''); setPassword(''); setPassword2('');
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setError('Забагато спроб. Спробуйте пізніше.');
      else setError(apiErrorText(err, 'Не вдалося змінити пароль. Спробуйте пізніше.'));
    } finally {
      setSaving(false);
    }
  };

  const input = 'w-full border border-input rounded-lg px-3 py-2';
  return (
    <div className="max-w-2xl mx-auto">
      <Link href="/me" className="text-sm text-link hover:underline">← До кабінету</Link>
      <h1 className="text-2xl font-medium text-foreground mt-2 mb-6">Безпека</h1>

      <EmailChangeSection email={user.email} />

      <section className="bg-card border border-border rounded-2xl p-6 mb-6">
        <h2 className="text-lg font-medium text-foreground mb-4">Зміна пароля</h2>
        <form onSubmit={submit} className="space-y-4">
          <div>
            <label htmlFor="old-password" className="block text-sm font-medium text-foreground mb-1">Поточний пароль</label>
            <input id="old-password" type="password" required autoComplete="current-password" className={input}
              value={oldPassword} onChange={(e) => setOldPassword(e.target.value)} />
          </div>
          <div>
            <label htmlFor="new-password" className="block text-sm font-medium text-foreground mb-1">Новий пароль</label>
            <input id="new-password" type="password" required autoComplete="new-password" className={input}
              value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          <div>
            <label htmlFor="new-password2" className="block text-sm font-medium text-foreground mb-1">Повторіть новий пароль</label>
            <input id="new-password2" type="password" required autoComplete="new-password" className={input}
              value={password2} onChange={(e) => setPassword2(e.target.value)} />
          </div>
          {hasSignInMethods && (
            <label className="flex min-h-11 items-center gap-2 text-sm text-foreground">
              <input type="checkbox" className="size-4" checked={disconnectMethods}
                onChange={(e) => setDisconnectMethods(e.target.checked)} />
              Відключити інші способи входу
            </label>
          )}
          {error && <p role="alert" data-testid="form-error" className="text-destructive text-sm">{error}</p>}
          {done && (
            <p role="status" className="text-success text-sm">Пароль змінено, інші пристрої вийшли з акаунту</p>
          )}
          <button type="submit" disabled={saving}
            className="bg-primary hover:bg-primary/90 text-primary-foreground font-medium px-5 py-2.5 rounded-xl disabled:opacity-60 transition-colors">
            {saving ? 'Зберігаємо...' : 'Змінити пароль'}
          </button>
        </form>
      </section>

      <SignInMethodsSection version={methodsVersion} onConnectedChange={setHasSignInMethods} />

      <SessionsSection onLogoutAll={logoutAll} />
    </div>
  );
}
