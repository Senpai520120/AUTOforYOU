'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRequireAuth } from '@/lib/use-require-auth';
import { dealersApi } from '@/api/dealers';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import LoadingState from '@/components/ui/LoadingState';
import Captcha from '@/components/ui/Captcha';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import { apiErrorText, useAuthConfig, useCaptchaState } from '@/lib/captcha';
import { DEALER_APPLY_LABEL, DEALER_PAGE_LABEL, AGE_18_LABEL, AGE_18_REQUIRED } from '@/lib/labels';
import { isEmailNotVerified } from '@/lib/email-verify';
import type { DealerApplication } from '@/lib/types';

/** The form is only for those who may send it: a dealer and a waiting applicant see where they stand instead. */
export default function DealerApplyPage() {
  const { user, loading } = useRequireAuth();
  const [application, setApplication] = useState<DealerApplication | null | undefined>(undefined);
  const [loadError, setLoadError] = useState<unknown>(null);

  const load = useCallback(() => {
    dealersApi.application().then(found => { setApplication(found); setLoadError(null); }).catch(setLoadError);
  }, []);

  const signedIn = !!user;
  useEffect(() => {
    if (signedIn) load();
  }, [signedIn, load]);

  if (loading || !user) return <LoadingState />;
  if (loadError) return <ErrorState error={loadError} onRetry={load} />;
  if (application === undefined) return <LoadingState />;

  if (user.is_verified_dealer) {
    return (
      <Shell>
        <EmptyState title="Ви вже перевірений дилер" hint="Нова заявка не потрібна."
          action={{ label: DEALER_PAGE_LABEL, href: '/me/dealer-page' }} />
      </Shell>
    );
  }
  if (application?.status === 'pending') {
    return (
      <Shell>
        <div role="status">
          <EmptyState title="Заявка на розгляді"
            hint={`${application.company_name}, подано ${new Date(application.created_at).toLocaleDateString('uk-UA')}. Рішення надійде на пошту та в сповіщення на сайті.`}
            action={{ label: 'До кабінету', href: '/me' }} />
        </div>
      </Shell>
    );
  }
  return (
    <Shell>
      <ApplyForm previous={application?.status === 'rejected' ? application : null} onSent={setApplication} />
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="max-w-lg mx-auto">
      <CabinetBackLink />
      <h1 className="text-2xl font-medium text-foreground mb-2">{DEALER_APPLY_LABEL}</h1>
      {children}
    </div>
  );
}

/** `previous`: a rejected application, so that the applicant corrects it instead of typing everything again. */
function ApplyForm({ previous, onSent }: {
  previous: DealerApplication | null;
  onSent: (application: DealerApplication) => void;
}) {
  const [form, setForm] = useState({
    company_name: previous?.company_name ?? '',
    full_name: previous?.full_name ?? '',
    contact_phone: previous?.contact_phone ?? '',
    documents: previous?.documents ?? '',
  });
  const [agreedToProcessing, setAgreedToProcessing] = useState(false);
  const [confirmedAge18, setConfirmedAge18] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notVerified, setNotVerified] = useState(false);
  const { config } = useAuthConfig();
  const captcha = useCaptchaState();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!agreedToProcessing) {
      setError('Для подання заявки потрібна згода на обробку персональних даних.');
      return;
    }
    if (!confirmedAge18) {
      setError(AGE_18_REQUIRED);
      return;
    }
    setError(null);
    setNotVerified(false);
    setSubmitting(true);
    try {
      onSent(await dealersApi.apply({
        company_name: form.company_name,
        full_name: form.full_name,
        contact_phone: form.contact_phone,
        documents: form.documents || undefined,
        agreed_to_processing: agreedToProcessing,
        confirmed_age_18: confirmedAge18,
        ...captcha.payload(),
      }));
    } catch (err: unknown) {
      if (isEmailNotVerified(err)) setNotVerified(true);
      else setError(apiErrorText(err, 'Помилка при поданні заявки. Спробуйте ще раз.'));
    } finally {
      setSubmitting(false);
      captcha.bump(); // токен одноразовий: новий після кожної відповіді сервера
    }
  };

  return (
    <>
      <p className="text-muted-foreground mb-8 text-sm">
        Заповніть форму, і менеджер розгляне заявку. Після схвалення відкриються власна сторінка дилера й оптовий каталог.
      </p>

      {previous && (
        <div role="status" className="mb-6 rounded-xl border border-destructive/40 bg-destructive/5 p-4 text-sm">
          <p className="font-medium text-foreground">Попередню заявку відхилено</p>
          {previous.review_notes && <p className="mt-1 whitespace-pre-line">Причина: {previous.review_notes}</p>}
          <p className="mt-1 text-muted-foreground">Виправте дані нижче й подайте заявку ще раз.</p>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-5 bg-card rounded-2xl shadow-sm border border-border p-6">
        <div>
          <label htmlFor="company_name" className="block text-sm font-medium text-foreground mb-1">Назва компанії *</label>
          <input
            id="company_name"
            required
            autoComplete="organization"
            value={form.company_name}
            onChange={e => setForm(f => ({ ...f, company_name: e.target.value }))}
            placeholder="ТОВ Авто Трейд"
            className="w-full border border-input rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
          />
        </div>

        <div>
          <label htmlFor="full_name" className="block text-sm font-medium text-foreground mb-1">ПІБ *</label>
          <input
            id="full_name"
            required
            autoComplete="name"
            value={form.full_name}
            onChange={e => setForm(f => ({ ...f, full_name: e.target.value }))}
            placeholder="Іван Петрович Іванов"
            className="w-full border border-input rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
          />
        </div>

        <div>
          <label htmlFor="contact_phone" className="block text-sm font-medium text-foreground mb-1">Контактний телефон *</label>
          <input
            id="contact_phone"
            required
            type="tel"
            inputMode="tel"
            autoComplete="tel"
            value={form.contact_phone}
            onChange={e => setForm(f => ({ ...f, contact_phone: e.target.value }))}
            placeholder="+380991234567"
            className="w-full border border-input rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
          />
        </div>

        <div>
          <label htmlFor="documents" className="block text-sm font-medium text-foreground mb-1">
            Посилання на документи <span className="text-muted-foreground font-normal">(необов&#39;язково)</span>
          </label>
          <input
            id="documents"
            type="url"
            value={form.documents}
            onChange={e => setForm(f => ({ ...f, documents: e.target.value }))}
            placeholder="https://drive.google.com/..."
            className="w-full border border-input rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
          />
          <p className="text-xs text-muted-foreground mt-1">Виписка з ЄДР, свідоцтво про реєстрацію або інший документ</p>
        </div>

        <div className="flex items-start gap-3 pt-1">
          <input
            id="agreed_to_processing"
            type="checkbox"
            checked={agreedToProcessing}
            onChange={e => setAgreedToProcessing(e.target.checked)}
            className="mt-1 h-4 w-4 shrink-0 rounded border-input text-primary focus:ring-2 focus:ring-ring"
          />
          <label htmlFor="agreed_to_processing" className="text-sm text-muted-foreground">
            Я даю згоду на обробку вказаних персональних даних (ПІБ, телефон, документи компанії)
            з метою розгляду цієї заявки, відповідно до{' '}
            <Link href="/privacy" className="text-link hover:underline" target="_blank">
              Політики конфіденційності
            </Link>
            .
          </label>
        </div>

        <div className="flex items-start gap-3">
          <input
            id="confirmed_age_18"
            type="checkbox"
            checked={confirmedAge18}
            onChange={e => setConfirmedAge18(e.target.checked)}
            className="mt-1 h-4 w-4 shrink-0 rounded border-input text-primary focus:ring-2 focus:ring-ring"
          />
          <label htmlFor="confirmed_age_18" className="text-sm text-muted-foreground">
            {AGE_18_LABEL}
          </label>
        </div>

        <Captcha config={config?.captcha ?? null} onToken={captcha.setToken}
          resetKey={captcha.resetKey} onHoneypot={captcha.setWebsite} />

        {notVerified && <EmailNotVerified />}
        {error && (
          <div className="bg-destructive/10 border border-destructive/40 text-destructive rounded-lg px-4 py-3 text-sm">
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={submitting || !captcha.ready}
          className="w-full bg-accent hover:bg-accent/90 disabled:opacity-60 text-accent-foreground font-medium py-2.5 rounded-xl transition-colors"
        >
          {submitting ? 'Відправляємо...' : 'Подати заявку'}
        </button>
      </form>
    </>
  );
}
