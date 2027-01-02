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
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import CityPicker from '@/components/services/CityPicker';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import { useAuth } from '@/lib/auth-context';
import { getErrorMessage } from '@/lib/errors';
import {
  PRO_KIND_LABELS, priceFromLabel,
  type MyProfile, type MyProfilePatch, type PriceCurrency, type ProKind, type ProfileField, type ProStatus,
  type ServiceCategory,
} from '@/lib/services';
import { useSiteConfig } from '@/lib/use-site-config';
import WorkCardsEditor from './WorkCardsEditor';
import NumberInput from '@/components/forms/NumberInput';
import PhoneInput from '@/components/forms/PhoneInput';
import { editableNumber } from '@/lib/number-input';

const STEPS = ['Послуги', 'Місто', 'Про себе', 'Роботи', 'Перевірка'] as const;

const FIELD_NAMES: Record<ProfileField, { label: string; step: number }> = {
  services: { label: 'спеціальність', step: 0 },
  city: { label: 'місто', step: 1 },
  kind: { label: 'тип (майстер чи СТО)', step: 2 },
  display_name: { label: 'ім’я або назва', step: 2 },
  phone: { label: 'телефон', step: 2 },
};

const STATUS_TEXT: Record<ProStatus, string> = {
  draft: 'Чернетка: профіль ще не видно в каталозі.',
  moderation: 'Профіль на модерації.',
  published: 'Профіль опубліковано. Зміни тексту чи фото повертають його на модерацію.',
  rejected: 'Модератор відхилив профіль. Виправте й надішліть ще раз.',
  blocked: 'Профіль заблоковано модератором.',
};

type Offers = Record<number, { price_from: string; currency: PriceCurrency }>;

const offersOf = (profile: MyProfile): Offers => Object.fromEntries(
  profile.services.map(s => [s.category, { price_from: editableNumber(s.price_from), currency: s.currency }]));

export default function ProfileWizard({ initial, categories }: { initial: MyProfile; categories: ServiceCategory[] }) {
  const [profile, setProfile] = useState(initial);
  const [form, setForm] = useState(initial);
  const [offers, setOffers] = useState<Offers>(() => offersOf(initial));
  const [step, setStep] = useState(0);
  const worksEnabled = useSiteConfig()?.service_works_enabled === true;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const { refreshUser } = useAuth();

  const set = <K extends keyof MyProfile>(key: K, value: MyProfile[K]) => setForm(f => ({ ...f, [key]: value }));

  const patchFor = (index: number): MyProfilePatch | null => {
    if (index === 0) {
      return {
        services: Object.entries(offers).map(([category, o]) => ({
          category: Number(category), price_from: o.price_from || null, currency: o.currency,
        })),
      };
    }
    if (index === 1) return { city: form.city };
    if (index === 2) {
      const { display_name, kind, phone, address, schedule, description, works_on_site } = form;
      return { display_name, kind, phone, address, schedule, description, works_on_site };
    }
    return null;
  };

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (e) {
      setError(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const apply = (saved: MyProfile) => {
    // The first save creates the profile: the cabinet and the menu must learn that this person is a master now.
    if (!profile.id) void refreshUser();
    setProfile(saved);
    setForm(saved);
    setOffers(offersOf(saved));
  };

  // A step is saved before leaving it, so nothing typed is lost by jumping between steps.
  const goTo = (next: number) => run(async () => {
    const patch = patchFor(step);
    if (patch) apply(await servicesApi.saveProfile(patch));
    setStep(next);
  });

  const total = Object.keys(FIELD_NAMES).length;
  const done = total - profile.missing.length;
  const canSubmit = profile.missing.length === 0 && (profile.status === 'draft' || profile.status === 'rejected');

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-border bg-card p-4 text-sm">
        <p data-testid="profile-status" className="font-medium text-foreground">{STATUS_TEXT[profile.status]}</p>
        {profile.moderation_comment && <p className="text-destructive">Причина: {profile.moderation_comment}</p>}
        <label className="mt-2 block">
          <span className="text-muted-foreground">Заповнено обов’язкових полів: {done} з {total}</span>
          <progress className="block h-2 w-full" value={done} max={total} />
        </label>
        {profile.missing.length > 0 && (
          <p className="mt-1">
            Ще заповнити:{' '}
            {profile.missing.map(field => (
              <button key={field} type="button" onClick={() => goTo(FIELD_NAMES[field].step)}
                className="mr-2 text-link underline">{FIELD_NAMES[field].label}</button>
            ))}
          </p>
        )}
      </div>

      <ol className="flex flex-wrap gap-2" aria-label="Кроки">
        {STEPS.map((title, index) => (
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
            <legend className={FIELD_LABEL_CLASS}>Оберіть послуги та вкажіть ціну «від» (необов’язково)</legend>
            {categories.map(c => {
              const offer = offers[c.id];
              return (
                <div key={c.id} className="flex flex-wrap items-center gap-2">
                  <label className="flex min-h-11 flex-1 items-center gap-2 text-sm">
                    <input type="checkbox" className="size-4" checked={!!offer}
                      onChange={e => setOffers(current => {
                        const next = { ...current };
                        if (e.target.checked) next[c.id] = { price_from: '', currency: 'UAH' };
                        else delete next[c.id];
                        return next;
                      })} />
                    {c.name}
                  </label>
                  {offer && (
                    <div className="flex w-full gap-2 pl-6 sm:w-auto sm:pl-0">
                      <NumberInput plain min={0} aria-label={`Ціна від: ${c.name}`} placeholder="Ціна від"
                        value={offer.price_from} className={`${FIELD_CLASS} !w-32`}
                        onValueChange={price_from => setOffers(o => ({ ...o, [c.id]: { ...offer, price_from } }))} />
                      <select aria-label={`Валюта: ${c.name}`} value={offer.currency} className={`${FIELD_CLASS} !w-24`}
                        onChange={e => setOffers(o => ({ ...o, [c.id]: { ...offer, currency: e.target.value as PriceCurrency } }))}>
                        <option value="UAH">грн</option>
                        <option value="USD">USD</option>
                        <option value="EUR">EUR</option>
                      </select>
                    </div>
                  )}
                </div>
              );
            })}
          </fieldset>
        )}

        {step === 1 && (
          <CityPicker initialRegion={form.region} city={form.city} cityName={form.city_name}
            onChange={(city, city_name) => setForm(f => ({ ...f, city, city_name }))} />
        )}

        {step === 2 && (
          <>
            <label className="block">
              <span className={FIELD_LABEL_CLASS}>Тип</span>
              <select value={form.kind} onChange={e => set('kind', e.target.value as ProKind | '')} className={FIELD_CLASS}>
                <option value="">Оберіть</option>
                {Object.entries(PRO_KIND_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <label className="block">
              <span className={FIELD_LABEL_CLASS}>Ім’я або назва</span>
              <input value={form.display_name} maxLength={100} className={FIELD_CLASS}
                onChange={e => set('display_name', e.target.value)} />
            </label>
            <div>
              <label htmlFor="master-phone" className={FIELD_LABEL_CLASS}>Телефон (бачать лише зареєстровані)</label>
              {form.phone_locked ? (
                <input id="master-phone" type="tel" value={form.phone} className={FIELD_CLASS} readOnly
                  placeholder="Номер ще не підтверджено" aria-describedby="master-phone-hint" />
              ) : (
                <PhoneInput id="master-phone" value={form.phone} onValueChange={value => set('phone', value)} />
              )}
            </div>
            {form.phone_locked && (
              <p id="master-phone-hint" className="text-xs text-muted-foreground">
                Показуємо лише номер, підтверджений через Telegram.{' '}
                <Link href="/me/telegram" className="text-link underline">
                  {form.phone ? 'Змінити номер' : 'Підтвердити номер'}
                </Link>
              </p>
            )}
            <label className="block">
              <span className={FIELD_LABEL_CLASS}>Адреса (необов’язково)</span>
              <input value={form.address} maxLength={200} className={FIELD_CLASS}
                onChange={e => set('address', e.target.value)} />
            </label>
            <label className="block">
              <span className={FIELD_LABEL_CLASS}>Графік</span>
              <input value={form.schedule} maxLength={200} className={FIELD_CLASS}
                onChange={e => set('schedule', e.target.value)} />
            </label>
            <label className="block">
              <span className={FIELD_LABEL_CLASS}>Про себе (без телефонів і посилань)</span>
              <textarea rows={5} maxLength={3000} value={form.description} className={FIELD_CLASS}
                onChange={e => set('description', e.target.value)} />
            </label>
            <label className="flex min-h-11 items-center gap-2 text-sm">
              <input type="checkbox" className="size-4" checked={form.works_on_site}
                onChange={e => set('works_on_site', e.target.checked)} />
              Виїжджаю до клієнта
            </label>
          </>
        )}

        {step === 3 && (
          <PhotosStep profile={profile} busy={busy}
            onAdd={(file, caption) => run(async () => {
              await servicesApi.addPhoto(file, caption);
              apply(await servicesApi.myProfile());
            })}
            onDelete={id => run(async () => {
              await servicesApi.deletePhoto(id);
              apply(await servicesApi.myProfile());
            })} />
        )}

        {step === 3 && worksEnabled && (
          <WorkCardsEditor works={profile.works} busy={busy}
            onAdd={work => run(async () => {
              await servicesApi.addWork(work);
              apply(await servicesApi.myProfile());
            })}
            onDelete={id => run(async () => {
              await servicesApi.deleteWork(id);
              apply(await servicesApi.myProfile());
            })}
            onMove={(id, position) => run(async () => {
              await servicesApi.moveWork(id, position);
              apply(await servicesApi.myProfile());
            })} />
        )}

        {step === 4 && (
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
            {canSubmit && (
              <Button type="button" disabled={busy}
                onClick={() => run(async () => apply(await servicesApi.submitProfile()))}>
                Надіслати на модерацію
              </Button>
            )}
            {profile.status === 'published' && (
              <p><Link href={`/services/pro/${profile.id}`} className="text-link underline">Відкрити профіль у каталозі</Link></p>
            )}
          </div>
        )}

        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {step < STEPS.length - 1 && (
          <Button type="button" disabled={busy} onClick={() => goTo(step + 1)}>Зберегти й далі</Button>
        )}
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
