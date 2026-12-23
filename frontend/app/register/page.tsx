'use client';
import { trackEvent } from '@/lib/analytics';
import { Suspense, useEffect, useId, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { safeNext } from '@/lib/safe-next';
import ListingSubmitNotice, { isListingSubmitNext } from '@/components/ui/ListingSubmitNotice';
import Link from 'next/link';
import { apiFetch } from '@/api/client';
import Captcha from '@/components/ui/Captcha';
import { AGE_18_LABEL, AGE_18_REQUIRED } from '@/lib/labels';
import { useAuthConfig, useCaptchaState } from '@/lib/captcha';
import { getAttribution } from '@/lib/attribution';
import { focusFirstInvalid, splitFieldErrors } from '@/lib/form-errors';
import { PASSWORD_MIN_LENGTH, useFieldValidation } from '@/lib/field-validity';
import { Button } from '@/components/shadcn/button';
import { PasswordRequirements } from '@/components/forms/PasswordRequirements';
import {
  AccountTypeFields, AccountTypeNextSteps, accountProfileErrors, accountProfilePayload, DEFAULT_ACCOUNT_PROFILE,
} from '@/components/forms/AccountTypeFields';

const FIELD_KEYS = ['first_name', 'email', 'phone', 'password', 'password2', 'account_types', 'import_regions'] as const;

export default function RegisterPage() {
  // useSearchParams без Suspense ламає пререндер сторінки під час build.
  return (
    <Suspense fallback={null}>
      <RegisterForm />
    </Suspense>
  );
}

function RegisterForm() {
  const next = safeNext(useSearchParams().get('next'));
  const loginHref = next === '/me' ? '/login' : `/login?${new URLSearchParams({ next })}`;
  const { config } = useAuthConfig();
  const idPrefix = useId();
  const captcha = useCaptchaState();
  const [registeredEmail, setRegisteredEmail] = useState<string | null>(null);
  const [emailSent, setEmailSent] = useState(true);
  const [isAdult, setIsAdult] = useState(false);
  const [account, setAccount] = useState(DEFAULT_ACCOUNT_PROFILE);
  const [form, setForm] = useState({ email: '', password: '', password2: '', first_name: '', phone: '' });
  const [agreedToTerms, setAgreedToTerms] = useState(false);
  const [error, setError] = useState('');
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [focusTick, setFocusTick] = useState(0);
  const formRef = useRef<HTMLFormElement>(null);
  const [loading, setLoading] = useState(false);

  // Після відповіді сервера з помилками полів фокус іде на перше помилкове (як у LeadForm, 10.12).
  useEffect(() => {
    if (focusTick) focusFirstInvalid(formRef.current);
  }, [focusTick]);

  const v = useFieldValidation();
  const set = (k: string, val: string) => setForm(f => ({ ...f, [k]: val }));

  // Typing in a field clears its server error; native rules are rechecked on the spot (10.36 item 1).
  const onFieldChange = (el: HTMLInputElement) => {
    set(el.name, el.value);
    const pw2 = formRef.current?.elements.namedItem('password2') as HTMLInputElement | null;
    if (pw2) {
      const pw = el.name === 'password' ? el.value : form.password;
      const repeat = el.name === 'password2' ? el.value : form.password2;
      pw2.setCustomValidity(repeat && repeat !== pw ? 'Паролі не збігаються' : '');
      v.recheck(pw2);
    }
    if (fieldErrors[el.name]) setFieldErrors(fe => ({ ...fe, [el.name]: '' }));
    v.recheck(el);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!agreedToTerms) {
      setError('Необхідно погодитися з Умовами та Політикою конфіденційності');
      return;
    }
    if (!isAdult) {
      setError(AGE_18_REQUIRED);
      return;
    }
    const accountErrors = accountProfileErrors(account);
    if (Object.keys(accountErrors).length) {
      setError(''); setFieldErrors(accountErrors); setFocusTick(t => t + 1);
      return;
    }
    setLoading(true); setError(''); setFieldErrors({});
    try {
      // Джерело візиту (2.14) — лише з sessionStorage; порожнє не надсилається.
      const attribution = getAttribution();
      const resp = await apiFetch<{ email_sent?: boolean }>('/api/v1/auth/register/', {
        method: 'POST',
        body: JSON.stringify({
          ...form, ...accountProfilePayload(account), agreed_to_terms: true, confirmed_age_18: true, ...captcha.payload(),
          ...(Object.keys(attribution).length ? { attribution } : {}),
        }),
      });
      setEmailSent(resp?.email_sent !== false); // A8: false — пошта не налаштована
      setRegisteredEmail(form.email);
      trackEvent('sign_up', { source: 'register' });
    } catch (err: unknown) {
      const { fieldErrors: fe, general } = splitFieldErrors(err, FIELD_KEYS, 'Помилка реєстрації');
      setFieldErrors(fe);
      setError(general);
      if (Object.keys(fe).length) setFocusTick(t => t + 1);
    } finally {
      setLoading(false);
      captcha.bump(); // токен одноразовий: новий після кожної відповіді сервера
    }
  };

  if (registeredEmail) {
    return (
      <div className="max-w-md mx-auto mt-10">
        <div className="bg-card border border-border rounded-2xl p-8 shadow-sm text-center">
          <h1 className="text-2xl font-medium text-foreground mb-3">Перевірте пошту</h1>
          {emailSent ? (
            <p className="text-muted-foreground text-sm" data-testid="register-email-sent">
              Якщо адреса <strong>{registeredEmail}</strong> доступна, ми надіслали на неї лист із
              посиланням для підтвердження. Перейдіть за посиланням, щоб активувати всі функції.
            </p>
          ) : (
            <p className="text-muted-foreground text-sm" data-testid="register-email-unavailable">
              Відправка листів тимчасово не налаштована, зверніться до підтримки. Лист із
              підтвердженням не надіслано.
            </p>
          )}
          <AccountTypeNextSteps types={account.account_types}
            hrefFor={path => `/login?${new URLSearchParams({ next: path })}`} />
          <p className="mt-4 text-sm text-muted-foreground">
            <Link href={loginHref} className="text-link hover:underline">Перейти до входу</Link>
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-md mx-auto mt-10">
      <div className="bg-card border border-border rounded-2xl p-8 shadow-sm">
        <h1 className="text-2xl font-medium text-foreground mb-6">Реєстрація</h1>
        {isListingSubmitNext(next) && <ListingSubmitNotice />}
        <form ref={formRef} onSubmit={submit} className="space-y-4">
          <AccountTypeFields value={account} errors={fieldErrors}
            onChange={next => { setAccount(next); setFieldErrors(fe => ({ ...fe, account_types: '', import_regions: '' })); }} />
          {[
            { label: "Ім'я", key: 'first_name', type: 'text', autoComplete: 'given-name' },
            { label: 'Email', key: 'email', type: 'email', autoComplete: 'email', inputMode: 'email' as const },
            { label: 'Телефон', key: 'phone', type: 'tel', placeholder: '+380XXXXXXXXX', autoComplete: 'tel', inputMode: 'tel' as const },
            { label: 'Пароль', key: 'password', type: 'password', autoComplete: 'new-password' },
            { label: 'Підтвердити пароль', key: 'password2', type: 'password', autoComplete: 'new-password' },
          ].map(f => {
            const id = `${idPrefix}-${f.key}`;
            const err = fieldErrors[f.key] || v.errors[f.key];
            const describedBy = [err ? `${id}-err` : '', f.key === 'password' ? `${idPrefix}-pw-rules` : ''].filter(Boolean).join(' ') || undefined;
            return (
              <div key={f.key}>
                <label htmlFor={id} className="block text-sm font-medium text-foreground mb-1">{f.label}</label>
                <input id={id} name={f.key} type={f.type} autoComplete={f.autoComplete} inputMode={f.inputMode}
                  className="w-full border border-input rounded-lg px-3 py-2 text-base focus:outline-none focus:ring-2 focus:ring-ring aria-[invalid=true]:border-destructive"
                  placeholder={'placeholder' in f ? f.placeholder : undefined}
                  value={form[f.key as keyof typeof form]} onChange={e => onFieldChange(e.currentTarget)} onBlur={v.onBlur}
                  minLength={f.key === 'password' ? PASSWORD_MIN_LENGTH : undefined}
                  aria-invalid={err ? true : undefined} aria-describedby={describedBy}
                  required={f.key !== 'first_name' && f.key !== 'phone'} />
                {/* The last field sits right above the checkboxes: reserve its error line so a blur error
                    does not push the checkbox away from the pointer mid-click. */}
                {f.key === 'password2'
                  ? <p id={`${id}-err`} data-testid={err ? `${f.key}-error` : undefined} className="mt-1 min-h-5 text-sm text-destructive">{err}</p>
                  : err && <p id={`${id}-err`} data-testid={`${f.key}-error`} className="mt-1 text-sm text-destructive">{err}</p>}
                {f.key === 'password' && (
                  <div className="mt-2">
                    <PasswordRequirements id={`${idPrefix}-pw-rules`} password={form.password} password2={form.password2} />
                  </div>
                )}
              </div>
            );
          })}
          <div className="flex items-start gap-3 pt-1">
            <input
              id="agreed_to_terms"
              type="checkbox"
              checked={agreedToTerms}
              onChange={e => setAgreedToTerms(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-input accent-primary focus:ring-2 focus:ring-ring cursor-pointer"
              required
            />
            <label htmlFor="agreed_to_terms" className="text-sm text-muted-foreground cursor-pointer leading-snug">
              Погоджуюсь з{' '}
              <Link href="/terms" className="text-link hover:underline" target="_blank" rel="noopener">
                Умовами використання
              </Link>{' '}
              та{' '}
              <Link href="/privacy" className="text-link hover:underline" target="_blank" rel="noopener">
                Політикою конфіденційності
              </Link>
            </label>
          </div>

          <div className="flex items-start gap-3">
            <input
              id="confirmed_age_18"
              type="checkbox"
              checked={isAdult}
              onChange={e => setIsAdult(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-input accent-primary focus:ring-2 focus:ring-ring cursor-pointer"
              required
            />
            <label htmlFor="confirmed_age_18" className="text-sm text-muted-foreground cursor-pointer leading-snug">
              {AGE_18_LABEL}
            </label>
          </div>

          <Captcha config={config?.captcha ?? null} onToken={captcha.setToken}
            resetKey={captcha.resetKey} onHoneypot={captcha.setWebsite} />

          {error && <p role="alert" className="text-destructive text-sm">{error}</p>}
          <Button type="submit" disabled={loading || !captcha.ready}
            className="w-full rounded-xl bg-accent text-accent-foreground hover:bg-accent/90">
            {loading ? 'Реєстрація...' : 'Зареєструватися'}
          </Button>
        </form>
        <p className="mt-4 text-sm text-center text-muted-foreground">
          Вже є акаунт? <Link href={loginHref} className="text-link underline">Увійти</Link>
        </p>
      </div>
    </div>
  );
}
