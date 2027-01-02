'use client';
/**
 * The master's profile, step by step. Every «Далі» saves the step as a draft; steps can be skipped and
 * finished
 * later, only sending to moderation needs the fields listed in `missing`.
 */
import MediaImage from '@/components/ui/MediaImage';
import Link from 'next/link';
import { useState } from 'react';
import { servicesApi } from '@/api/services';
import CityAutocomplete from '@/components/local/CityAutocomplete';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import FieldError from '@/components/ui/FieldError';
import { useAuth } from '@/lib/auth-context';
import { getErrorMessage } from '@/lib/errors';
import { splitFieldErrors } from '@/lib/form-errors';
import { hasUnsaved, MASTER_FIELDS, MASTER_STEPS, offersOf, stepPatch, withAccountName, type Offers } from '@/lib/master-profile';
import {
  PRO_KIND_LABELS, priceFromLabel,
  type MyProfile, type PriceCurrency, type ProKind, type ProStatus, type ServiceCategory,
} from '@/lib/services';
import { useSiteConfig } from '@/lib/use-site-config';
import WorkCardsEditor from './WorkCardsEditor';
import NumberInput from '@/components/forms/NumberInput';
import PhoneInput from '@/components/forms/PhoneInput';

/** Server errors shown next to their field; the rest goes under the step. */
const FIELD_ERRORS = ['city', 'kind', 'display_name', 'phone', 'address', 'schedule', 'description'] as const;
/** Fields of the «Додатково» block: an error in one of them opens it. */
const EXTRA_FIELDS = ['phone', 'address', 'schedule', 'description'];

const CITY_SEARCH = { minChars: 2, limit: 20 };

const STATUS_TEXT: Record<ProStatus, string> = {
  draft: 'Чернетка: профіль ще не видно в каталозі.',
  moderation: 'Профіль на модерації.',
  published: 'Профіль опубліковано. Зміни тексту чи фото повертають його на модерацію.',
  rejected: 'Модератор відхилив профіль. Виправте й надішліть ще раз.',
  blocked: 'Профіль заблоковано модератором.',
};

export default function ProfileWizard({ initial, categories }: { initial: MyProfile; categories: ServiceCategory[] }) {
  const { user, refreshUser } = useAuth();
  const [profile, setProfile] = useState(initial);
  const [form, setForm] = useState(() => withAccountName(initial, user));
  const [offers, setOffers] = useState<Offers>(() => offersOf(initial));
  const [step, setStep] = useState(0);
  // Open when there is something in it: a rejected master comes to fix exactly these fields.
  const [hasExtra] = useState(() => !!(initial.description || initial.address || initial.schedule || initial.photos.length));
  const worksEnabled = useSiteConfig()?.service_works_enabled === true;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  const set = <K extends keyof MyProfile>(key: K, value: MyProfile[K]) => {
    setForm(f => ({ ...f, [key]: value }));
    setFieldErrors(current => ({ ...current, [key]: '' }));
  };
  const invalid = (name: string) => ({
    'aria-invalid': !!fieldErrors[name], 'aria-describedby': fieldErrors[name] ? `err-master-${name}` : undefined,
  });

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError('');
    setFieldErrors({});
    try {
      await action();
    } catch (e) {
      const split = splitFieldErrors(e, FIELD_ERRORS, getErrorMessage(e));
      setFieldErrors(split.fieldErrors);
      setError(split.general);
    } finally {
      setBusy(false);
    }
  };

  const apply = (saved: MyProfile) => {
    // The first save creates the profile: the cabinet and the menu must learn that this person is a master now.
    if (!profile.id) void refreshUser();
    setProfile(saved);
    setForm(withAccountName(saved, user));
    setOffers(offersOf(saved));
  };

  // A step is saved before leaving it, so nothing typed is lost by jumping between steps.
  const goTo = (next: number) => run(async () => {
    const patch = stepPatch(step, form, offers);
    if (patch) apply(await servicesApi.saveProfile(patch));
    setStep(next);
  });

  // Photos are saved at once and must not wipe what is typed on the same step.
  const saveNow = (action: () => Promise<unknown>) => run(async () => {
    await action();
    setProfile(await servicesApi.myProfile());
  });

  const total = Object.keys(MASTER_FIELDS).length;
  const done = total - profile.missing.length;
  const canSubmit = profile.missing.length === 0 && (profile.status === 'draft' || profile.status === 'rejected');
  const unsaved = hasUnsaved(step, profile, form, offers);
  const last = MASTER_STEPS.length - 1;
  const cityValue = form.city ? {
    id: form.city, name: form.city_name, label: form.city_name, region: form.region ?? 0, region_name: '', district_name: '',
  } : null;

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-border bg-card p-4 text-sm">
        <p data-testid="profile-status" className="font-medium text-foreground">{STATUS_TEXT[profile.status]}</p>
        {profile.moderation_comment && <p className="text-destructive">Причина: {profile.moderation_comment}</p>}
        <label className="mt-2 block">
          <span className="text-muted-foreground">Заповнено обов’язкових полів: {done} з {total}</span>
          <progress className="block h-2 w-full" value={done} max={total} />
        </label>
      </div>

      <p className="text-sm font-medium text-foreground sm:hidden">Крок {step + 1} з {MASTER_STEPS.length}: {MASTER_STEPS[step]}</p>
      <ol className="hidden flex-wrap gap-2 sm:flex" aria-label="Кроки">
        {MASTER_STEPS.map((title, index) => (
          <li key={title}>
            <Button type="button" size="sm" variant={index === step ? 'default' : 'outline'} disabled={busy}
              aria-current={index === step ? 'step' : undefined} onClick={() => goTo(index)}>
              {index + 1}. {title}
            </Button>
          </li>
        ))}
      </ol>

      <div className="space-y-3 rounded-xl border border-border bg-card p-4">
        {step === 0 && (
          <fieldset className="space-y-2">
            <legend className={FIELD_LABEL_CLASS}>Оберіть свої спеціальності *</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {categories.map(c => {
                const offer = offers[c.id];
                return (
                  <div key={c.id} className="rounded-lg border border-border has-[:checked]:border-primary has-[:checked]:bg-secondary">
                    <label className="flex min-h-12 cursor-pointer items-center gap-3 px-3 py-2 text-sm">
                      <input type="checkbox" className="size-5 shrink-0" checked={!!offer}
                        onChange={e => setOffers(current => {
                          const next = { ...current };
                          if (e.target.checked) next[c.id] = { price_from: '', currency: 'UAH' };
                          else delete next[c.id];
                          return next;
                        })} />
                      {c.name}
                    </label>
                    {offer && (
                      <div className="px-3 pb-3">
                        <span className="mb-1 block text-xs text-muted-foreground" aria-hidden="true">Ціна від (необов’язково)</span>
                        <div className="flex gap-2">
                          <NumberInput plain min={0} aria-label={`Ціна від: ${c.name}`} placeholder="напр. 500"
                            value={offer.price_from} className={`${FIELD_CLASS} !w-32`}
                            onValueChange={price_from => setOffers(o => ({ ...o, [c.id]: { ...offer, price_from } }))} />
                          <select aria-label={`Валюта: ${c.name}`} value={offer.currency} className={`${FIELD_CLASS} !w-24`}
                            onChange={e => setOffers(o => ({ ...o, [c.id]: { ...offer, currency: e.target.value as PriceCurrency } }))}>
                            <option value="UAH">грн</option>
                            <option value="USD">USD</option>
                            <option value="EUR">EUR</option>
                          </select>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </fieldset>
        )}

        {step === 1 && (
          <CityAutocomplete id="master-city" label="Місто *" required value={cityValue} search={servicesApi.searchCities}
            minChars={CITY_SEARCH.minChars} limit={CITY_SEARCH.limit} hint="Почніть вводити: Київ, Бровари…"
            error={fieldErrors.city}
            onChange={option => setForm(f => ({ ...f, city: option?.id ?? null, city_name: option?.name ?? '', region: option?.region ?? null }))} />
        )}

        {step === 2 && (
          <>
            <label className="block">
              <span className={FIELD_LABEL_CLASS}>Тип *</span>
              <select value={form.kind} onChange={e => set('kind', e.target.value as ProKind | '')} className={FIELD_CLASS} {...invalid('kind')}>
                <option value="">Оберіть</option>
                {Object.entries(PRO_KIND_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
              <FieldError id="err-master-kind" text={fieldErrors.kind} />
            </label>
            <label className="block">
              <span className={FIELD_LABEL_CLASS}>Ім’я або назва *</span>
              <input value={form.display_name} maxLength={100} className={FIELD_CLASS} placeholder="напр. Олег або СТО «Мотор»"
                onChange={e => set('display_name', e.target.value)} {...invalid('display_name')} />
              <FieldError id="err-master-display_name" text={fieldErrors.display_name} />
            </label>
            <details open={hasExtra || EXTRA_FIELDS.some(name => fieldErrors[name]) || undefined}>
              <summary className="flex min-h-11 cursor-pointer items-center text-sm font-medium text-link">
                Додатково (можна пізніше)
              </summary>
              <div className="mt-2 space-y-3">
                <div>
                  <label htmlFor="master-phone" className={FIELD_LABEL_CLASS}>Телефон (бачать лише зареєстровані)</label>
                  {form.phone_locked ? (
                    <input id="master-phone" type="tel" value={form.phone} className={FIELD_CLASS} readOnly
                      placeholder="Номер ще не підтверджено" aria-describedby="master-phone-hint" />
                  ) : (
                    <PhoneInput id="master-phone" value={form.phone} onValueChange={value => set('phone', value)} error={fieldErrors.phone} />
                  )}
                  <p id="master-phone-hint" className="mt-1 text-xs text-muted-foreground">
                    Клієнти зможуть писати через сайт. Щоб показувати номер, підтвердьте його в Telegram.{' '}
                    {form.phone_locked && (
                      <Link href="/me/telegram" className="text-link underline">
                        {form.phone ? 'Змінити номер' : 'Підтвердити номер'}
                      </Link>
                    )}
                  </p>
                </div>
                <label className="block">
                  <span className={FIELD_LABEL_CLASS}>Адреса</span>
                  <input value={form.address} maxLength={200} className={FIELD_CLASS} placeholder="напр. вул. Київська, 10"
                    onChange={e => set('address', e.target.value)} {...invalid('address')} />
                  <FieldError id="err-master-address" text={fieldErrors.address} />
                </label>
                <label className="block">
                  <span className={FIELD_LABEL_CLASS}>Графік</span>
                  <input value={form.schedule} maxLength={200} className={FIELD_CLASS} placeholder="напр. Пн–Сб, 9:00–18:00"
                    onChange={e => set('schedule', e.target.value)} {...invalid('schedule')} />
                  <FieldError id="err-master-schedule" text={fieldErrors.schedule} />
                </label>
                <label className="block">
                  <span className={FIELD_LABEL_CLASS}>Про себе (без телефонів і посилань)</span>
                  <textarea rows={5} maxLength={3000} value={form.description} className={FIELD_CLASS}
                    placeholder="напр. 10 років ремонтую електрику, маю діагностичний сканер"
                    onChange={e => set('description', e.target.value)} {...invalid('description')} />
                  <FieldError id="err-master-description" text={fieldErrors.description} />
                </label>
                <label className="flex min-h-11 items-center gap-2 text-sm">
                  <input type="checkbox" className="size-4" checked={form.works_on_site}
                    onChange={e => set('works_on_site', e.target.checked)} />
                  Виїжджаю до клієнта
                </label>
                {/* Photos belong to a saved profile; the first «Далі» has created it. */}
                {profile.id > 0 && (
                  <PhotosStep profile={profile} busy={busy}
                    onAdd={(file, caption) => saveNow(() => servicesApi.addPhoto(file, caption))}
                    onDelete={id => saveNow(() => servicesApi.deletePhoto(id))} />
                )}
                {profile.id > 0 && worksEnabled && (
                  <WorkCardsEditor works={profile.works} busy={busy}
                    onAdd={work => saveNow(() => servicesApi.addWork(work))}
                    onDelete={id => saveNow(() => servicesApi.deleteWork(id))}
                    onMove={(id, position) => saveNow(() => servicesApi.moveWork(id, position))} />
                )}
              </div>
            </details>
          </>
        )}

        {step === last && (
          <div data-testid="profile-preview" className="space-y-2 text-sm">
            <p className="text-lg font-medium text-foreground">{profile.display_name || 'Без назви'}</p>
            <p className="text-muted-foreground">
              {[profile.kind && PRO_KIND_LABELS[profile.kind], profile.city_name,
                profile.works_on_site && 'виїжджає до клієнта'].filter(Boolean).join(' · ')}
            </p>
            <ul>
              {profile.services.map(s => <li key={s.category}>{s.category_name}: {priceFromLabel(s)}</li>)}
            </ul>
            {profile.description && <p className="whitespace-pre-line">{profile.description}</p>}
            <p className="text-muted-foreground">Фото робіт: {profile.photos.length}</p>
            {profile.missing.length > 0 && (
              <div>
                <p className="font-medium text-foreground">Щоб надіслати на перевірку, заповніть:</p>
                <ul>
                  {profile.missing.map(field => (
                    <li key={field}>
                      <button type="button" onClick={() => goTo(MASTER_FIELDS[field].step)}
                        className="min-h-11 text-link underline">{MASTER_FIELDS[field].label}</button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {profile.status === 'published' && (
              <p><Link href={`/services/pro/${profile.id}`} className="text-link underline">Відкрити профіль у каталозі</Link></p>
            )}
          </div>
        )}

        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <div className="flex flex-wrap items-center gap-3 border-t pt-3">
          {step > 0 && (
            <Button type="button" variant="outline" disabled={busy} onClick={() => goTo(step - 1)}>Назад</Button>
          )}
          {step < last && (
            <Button type="button" disabled={busy} onClick={() => goTo(step + 1)}>Далі</Button>
          )}
          {step === last && canSubmit && (
            <Button type="button" disabled={busy}
              onClick={() => run(async () => apply(await servicesApi.submitProfile()))}>
              Надіслати на перевірку
            </Button>
          )}
          <p role="status" className="text-xs text-muted-foreground">
            {busy ? 'Зберігаємо…' : unsaved ? 'Є незбережені зміни' : profile.id ? 'Збережено' : ''}
          </p>
        </div>
      </div>
    </div>
  );
}

function PhotosStep({ profile, busy, onAdd, onDelete }: {
  profile: MyProfile;
  busy: boolean;
  onAdd: (file: File, caption: string) => void;
  onDelete: (id: number) => void;
}) {
  const [caption, setCaption] = useState('');
  const [removing, setRemoving] = useState<number | null>(null);
  return (
    <>
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {profile.photos.map(photo => (
          <li key={photo.id} className="space-y-1">
            <div className="relative aspect-square overflow-hidden rounded-lg bg-secondary">
              <MediaImage src={photo.thumbnail} alt={photo.caption || 'Фото роботи'} fill sizes="200px" className="object-cover" />
            </div>
            {photo.caption && <p className="text-xs text-muted-foreground">{photo.caption}</p>}
            <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => setRemoving(photo.id)}>
              Видалити
            </Button>
          </li>
        ))}
      </ul>
      <ConfirmDialog open={removing !== null} title="Видалити фото?"
        message="Фото зникне з вашої сторінки. Відновити його не можна."
        confirmLabel="Видалити фото" onCancel={() => setRemoving(null)}
        onConfirm={() => { if (removing !== null) onDelete(removing); setRemoving(null); }} />
      <label className="block">
        <span className={FIELD_LABEL_CLASS}>Опис наступного фото (марка авто, що зроблено)</span>
        <input value={caption} maxLength={300} onChange={e => setCaption(e.target.value)} className={FIELD_CLASS} />
      </label>
      <label className="block">
        <span className={FIELD_LABEL_CLASS}>Додати фото роботи</span>
        <input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} className="text-sm"
          onChange={e => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file) { onAdd(file, caption); setCaption(''); }
          }} />
      </label>
    </>
  );
}
