'use client';
import { useEffect, useRef, useState } from 'react';
import { ApiError, apiPost } from '@/api/client';
import { useRequireAuth } from '@/lib/use-require-auth';
import { focusFirstInvalid, splitFieldErrors } from '@/lib/form-errors';
import FieldError from '@/components/ui/FieldError';
import { PasswordRequirements } from '@/components/forms/PasswordRequirements';
import { EmailChangeSection } from './EmailChangeSection';
import { SessionsSection } from './SessionsSection';
import { SignInMethodsSection } from './SignInMethodsSection';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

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
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const formRef = useRef<HTMLFormElement>(null);
  const [focusTick, setFocusTick] = useState(0);
  useEffect(() => {
    if (focusTick) focusFirstInvalid(formRef.current);
  }, [focusTick]);

  if (loading || !user) return null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true); setError(''); setFieldErrors({}); setDone(false);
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
      if (err instanceof ApiError && err.status === 429) setError(TOO_MANY_ATTEMPTS);
      else {
        const parsed = splitFieldErrors(
          err, ['old_password', 'new_password', 'new_password2'], 'Не вдалося змінити пароль. Спробуйте пізніше.',
        );
        setFieldErrors(parsed.fieldErrors);
        setError(parsed.general);
        setFocusTick(tick => tick + 1);
      }
    } finally {
      setSaving(false);
    }
  };

  const input = 'w-full border border-input rounded-lg px-3 py-2';
  const invalid = (field: string, errorId: string) => ({
    'aria-invalid': !!fieldErrors[field],
    'aria-describedby': fieldErrors[field] ? errorId : undefined,
  });
  const fixed = (field: string) => setFieldErrors(prev => (prev[field] ? { ...prev, [field]: '' } : prev));
  return (
    <div className="max-w-2xl mx-auto">
      <CabinetBackLink />
      <h1 className="text-2xl font-medium text-foreground mt-2 mb-6">Безпека</h1>

      <EmailChangeSection email={user.email} telegramConfirmation={Boolean(user.telegram_confirmation)} />

      <section className="bg-card border border-border rounded-2xl p-6 mb-6">
        <h2 className="text-lg font-medium text-foreground mb-4">Зміна пароля</h2>
        {user.email ? (
          <form method="post" ref={formRef} onSubmit={submit} className="space-y-4">
            <div>
              <label htmlFor="old-password" className="block text-sm font-medium text-foreground mb-1">Поточний пароль</label>
              <input id="old-password" type="password" required autoComplete="current-password" className={input}
                {...invalid('old_password', 'old-password-error')}
                value={oldPassword} onChange={(e) => { setOldPassword(e.target.value); fixed('old_password'); }} />
              <FieldError id="old-password-error" text={fieldErrors.old_password} />
            </div>
            <div>
              <label htmlFor="new-password" className="block text-sm font-medium text-foreground mb-1">Новий пароль</label>
              <input id="new-password" type="password" required autoComplete="new-password" className={input}
                aria-invalid={!!fieldErrors.new_password}
                aria-describedby={fieldErrors.new_password ? 'new-password-rules new-password-error' : 'new-password-rules'}
                value={password} onChange={(e) => { setPassword(e.target.value); fixed('new_password'); }} />
              <FieldError id="new-password-error" text={fieldErrors.new_password} />
            </div>
            <div>
              <label htmlFor="new-password2" className="block text-sm font-medium text-foreground mb-1">Повторіть новий пароль</label>
              <input id="new-password2" type="password" required autoComplete="new-password" className={input}
                {...invalid('new_password2', 'new-password2-error')}
                value={password2} onChange={(e) => { setPassword2(e.target.value); fixed('new_password2'); }} />
              <FieldError id="new-password2-error" text={fieldErrors.new_password2} />
            </div>
            <PasswordRequirements id="new-password-rules" password={password} password2={password2} />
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
        ) : (
          <p className="text-sm text-muted-foreground">Пароль працює разом з email. Спочатку додайте email.</p>
        )}
      </section>

      <SignInMethodsSection version={methodsVersion} hasEmail={Boolean(user.email)}
        onConnectedChange={setHasSignInMethods} />

      <SessionsSection onLogoutAll={logoutAll} />
    </div>
  );
}
