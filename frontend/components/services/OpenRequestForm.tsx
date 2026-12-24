'use client';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { servicesApi } from '@/api/services';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import Captcha from '@/components/ui/Captcha';
import CityPicker from '@/components/services/CityPicker';
import ErrorState from '@/components/ui/ErrorState';
import { apiErrorText, useAuthConfig, useCaptchaState } from '@/lib/captcha';
import { LIFETIME_DAYS, VISIT_LABELS, daysLabel, type ServiceCategory, type VisitType } from '@/lib/services';
import NumberInput from '@/components/forms/NumberInput';

const GENERIC_ERROR = 'Не вдалося опублікувати заявку. Спробуйте ще раз.';

export default function OpenRequestForm() {
  const router = useRouter();
  const { config } = useAuthConfig();
  const captcha = useCaptchaState();
  const [categories, setCategories] = useState<ServiceCategory[]>([]);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [city, setCity] = useState<{ id: number | null; name: string }>({ id: null, name: '' });
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    servicesApi.categories().then(setCategories).catch(setLoadError);
  }, []);

  if (loadError) return <ErrorState error={loadError} />;

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!city.id) {
      setError('Оберіть місто.');
      return;
    }
    const data = new FormData(event.currentTarget);
    const text = (name: string) => String(data.get(name) ?? '').trim();
    setSending(true);
    setError('');
    try {
      await servicesApi.createOpenRequest({
        category: Number(data.get('category')),
        city: city.id,
        car_make: text('car_make'),
        car_model: text('car_model'),
        car_year: text('car_year') ? Number(text('car_year')) : null,
        description: text('description'),
        visit: text('visit') as VisitType,
        budget_uah: text('budget_uah') || null,
        lifetime_days: Number(data.get('lifetime_days')),
        ...captcha.payload(),
      });
      router.push('/me/service-requests');
    } catch (e) {
      setError(apiErrorText(e, GENERIC_ERROR));
      captcha.bump();
      setSending(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3" data-testid="open-request-form">
      <label className="block">
        <span className={FIELD_LABEL_CLASS}>Послуга</span>
        <select name="category" required defaultValue="" className={FIELD_CLASS}>
          <option value="" disabled>Оберіть послугу</option>
          {categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      </label>
      <CityPicker city={city.id} cityName={city.name} onChange={(id, name) => setCity({ id, name })} />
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
        <textarea name="description" required maxLength={2000} rows={4} className={FIELD_CLASS}
          aria-describedby="open-request-privacy" />
      </label>
      <p id="open-request-privacy" className="text-xs text-muted-foreground">
        Опис бачать усі майстри. Не пишіть телефон, адресу чи посилання.
      </p>
      <fieldset>
        <legend className={FIELD_LABEL_CLASS}>Як зустрітися</legend>
        {(Object.keys(VISIT_LABELS) as VisitType[]).map(value => (
          <label key={value} className="flex min-h-11 items-center gap-2 text-sm">
            <input type="radio" name="visit" value={value} defaultChecked={value === 'any'} className="size-4" />
            {VISIT_LABELS[value]}
          </label>
        ))}
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Орієнтовний бюджет, грн (необовʼязково)</span>
          <NumberInput plain name="budget_uah" integer min={1} max={99999999}
            className={FIELD_CLASS} />
        </label>
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Скільки днів показувати</span>
          <select name="lifetime_days" defaultValue={LIFETIME_DAYS[LIFETIME_DAYS.length - 1]} className={FIELD_CLASS}>
            {LIFETIME_DAYS.map(d => <option key={d} value={d}>{daysLabel(d)}</option>)}
          </select>
        </label>
      </div>
      <Captcha config={config?.captcha ?? null} onToken={captcha.setToken} resetKey={captcha.resetKey}
        onHoneypot={captcha.setWebsite} />
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <p className="text-sm text-muted-foreground">Телефон побачить лише майстер, якого ви оберете.</p>
      <Button type="submit" className="w-full sm:w-auto" disabled={sending || !captcha.ready}>
        Опублікувати заявку
      </Button>
    </form>
  );
}
