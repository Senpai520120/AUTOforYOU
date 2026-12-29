'use client';
import Link from 'next/link';
import { useId, useState } from 'react';
import { servicesApi } from '@/api/services';
import PhoneInput from '@/components/forms/PhoneInput';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import Captcha from '@/components/ui/Captcha';
import { useAuth } from '@/lib/auth-context';
import { apiErrorText, useAuthConfig, useCaptchaState } from '@/lib/captcha';
import type { ProOffer } from '@/lib/services';

const GENERIC_ERROR = 'Не вдалося надіслати заявку. Спробуйте ще раз.';

export default function RequestForm({ proId, offers }: { proId: number; offers: ProOffer[] }) {
  const { user, loading } = useAuth();
  const { config, error: configError, retry: retryConfig } = useAuthConfig();
  const captcha = useCaptchaState();
  const phoneId = useId();
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState('');

  if (loading) return null;
  if (!user) {
    return (
      <p className="text-sm">
        <Link href={`/login?next=${encodeURIComponent(`/services/pro/${proId}`)}`} className="text-link underline">
          Увійдіть
        </Link>, щоб залишити заявку майстру.
      </p>
    );
  }
  if (sent) {
    return (
      <p role="status" className="text-sm text-foreground">
        Заявку надіслано. Статус видно в розділі{' '}
        <Link href="/me/service-requests" className="text-link underline">Мої заявки майстрам</Link>.
      </p>
    );
  }

  // FormData instead of state per field: the values are needed only once, on submit.
  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = (name: string) => String(data.get(name) ?? '').trim();
    setSending(true);
    setError('');
    try {
      await servicesApi.createRequest({
        master: proId,
        category: Number(data.get('category')),
        car_make: text('car_make'),
        car_model: text('car_model'),
        car_year: text('car_year') ? Number(text('car_year')) : null,
        description: text('description'),
        desired_date: text('desired_date') || null,
        contact_phone: text('contact_phone'),
        agreed_to_share: data.get('agreed_to_share') === 'on',
        ...captcha.payload(),
      });
      setSent(true);
    } catch (e) {
      setError(apiErrorText(e, GENERIC_ERROR));
      captcha.bump();
    } finally {
      setSending(false);
    }
  };

  return (
    <form method="post" onSubmit={submit} className="space-y-3" data-testid="service-request-form">
      <label className="block">
        <span className={FIELD_LABEL_CLASS}>Послуга</span>
        <select name="category" required className={FIELD_CLASS}>
          {offers.map(o => <option key={o.category} value={o.category}>{o.category_name}</option>)}
        </select>
      </label>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Марка</span>
          <input name="car_make" maxLength={50} className={FIELD_CLASS} />
        </label>
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Модель</span>
          <input name="car_model" maxLength={50} className={FIELD_CLASS} />
        </label>
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Рік</span>
          <input name="car_year" type="number" min={1900} max={2100} className={FIELD_CLASS} />
        </label>
      </div>
      <label className="block">
        <span className={FIELD_LABEL_CLASS}>Що потрібно зробити</span>
        <textarea name="description" required maxLength={2000} rows={4} className={FIELD_CLASS} />
      </label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Бажана дата</span>
          <input name="desired_date" type="date" className={FIELD_CLASS} />
        </label>
        <div>
          <label htmlFor={phoneId} className={FIELD_LABEL_CLASS}>Ваш телефон</label>
          <PhoneInput id={phoneId} name="contact_phone" required defaultValue={user.phone ?? ''} />
        </div>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" name="agreed_to_share" required className="mt-0.5 size-4" />
        <span>Погоджуюсь передати мій телефон цьому майстру, щоб він зв’язався зі мною</span>
      </label>
      <Captcha config={config?.captcha ?? null} onToken={captcha.setToken} resetKey={captcha.resetKey}
        onHoneypot={captcha.setWebsite} configFailed={configError} onRetryConfig={retryConfig} />
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <Button type="submit" disabled={sending || !captcha.ready}>Залишити заявку</Button>
    </form>
  );
}
