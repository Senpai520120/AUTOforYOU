'use client';
/**
 * The master's profile, step by step. Every "Далі" saves the step as a draft; steps can be skipped and finished
 * later, only sending to moderation needs the fields listed in `missing`.
 */
import Image from 'next/image';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { servicesApi } from '@/api/services';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import { getErrorMessage } from '@/lib/errors';
import {
  PRO_KIND_LABELS, priceFromLabel,
  type MyProfile, type MyProfilePatch, type PriceCurrency, type ProKind, type ProfileField, type ProStatus,
  type ServiceCategory,
} from '@/lib/services';

const STEPS = ['Послуги', 'Місто', 'Про себе', 'Роботи', 'Перевірка'] as const;

const FIELD_NAMES: Record<ProfileField, { label: string; step: number }> = {
  services: { label: 'спеціальність', step: 0 },
  city: { label: 'місто', step: 1 },
  kind: { label: 'тип (майстер чи СТО)', step: 2 },
  display_name: { label: 'імʼя або назва', step: 2 },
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
  profile.services.map(s => [s.category, { price_from: s.price_from ?? '', currency: s.currency }]));

export default function ProfileWizard({ initial, categories }: { initial: MyProfile; categories: ServiceCategory[] }) {
  const [profile, setProfile] = useState(initial);
  const [form, setForm] = useState(initial);
  const [offers, setOffers] = useState<Offers>(() => offersOf(initial));
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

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
          <span className="text-muted-foreground">Заповнено обовʼязкових полів: {done} з {total}</span>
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
            <legend className={FIELD_LABEL_CLASS}>Оберіть послуги та вкажіть ціну «від» (необовʼязково)</legend>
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
                    <>
                      <input type="number" min={0} step="0.01" aria-label={`Ціна від: ${c.name}`} placeholder="Ціна від"
                        value={offer.price_from} className={`${FIELD_CLASS} !w-32`}
                        onChange={e => setOffers(o => ({ ...o, [c.id]: { ...offer, price_from: e.target.value } }))} />
                      <select aria-label={`Валюта: ${c.name}`} value={offer.currency} className={`${FIELD_CLASS} !w-24`}
                        onChange={e => setOffers(o => ({ ...o, [c.id]: { ...offer, currency: e.target.value as PriceCurrency } }))}>
                        <option value="UAH">грн</option>
                        <option value="USD">USD</option>
                        <option value="EUR">EUR</option>
                      </select>
                    </>
                  )}
                </div>
              );
            })}
          </fieldset>
        )}

        {step === 1 && (
          <CityStep profile={form}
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
              <span className={FIELD_LABEL_CLASS}>Імʼя або назва</span>
              <input value={form.display_name} maxLength={100} className={FIELD_CLASS}
                onChange={e => set('display_name', e.target.value)} />
            </label>
            <label className="block">
              <span className={FIELD_LABEL_CLASS}>Телефон (бачать лише зареєстровані)</span>
              <input type="tel" value={form.phone} className={FIELD_CLASS} readOnly={form.phone_locked}
                placeholder={form.phone_locked ? 'Номер ще не підтверджено' : '+380XXXXXXXXX'}
                aria-describedby={form.phone_locked ? 'master-phone-hint' : undefined}
                onChange={e => set('phone', e.target.value)} />
            </label>
            {form.phone_locked && (
              <p id="master-phone-hint" className="text-xs text-muted-foreground">
                Показуємо лише номер, підтверджений через Telegram.{' '}
                <Link href="/me/telegram" className="text-link underline">
                  {form.phone ? 'Змінити номер' : 'Підтвердити номер'}
                </Link>
              </p>
            )}
            <label className="block">
              <span className={FIELD_LABEL_CLASS}>Адреса (необовʼязково)</span>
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

type City = { id: number; name: string; district_name: string };

function CityStep({ profile, onChange }: { profile: MyProfile; onChange: (city: number | null, name: string) => void }) {
  const [regions, setRegions] = useState<{ id: number; name: string }[]>([]);
  const [region, setRegion] = useState<number | null>(profile.region);
  const [query, setQuery] = useState('');
  const [cities, setCities] = useState<City[]>([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    servicesApi.regions().then(setRegions).catch(() => setFailed(true));
  }, []);

  useEffect(() => {
    if (!region) return;
    let alive = true;
    servicesApi.cities(region, query.trim())
      .then(list => { if (alive) setCities(list); })
      .catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; };
  }, [region, query]);

  // The chosen city may be outside the current search result: keep it selectable.
  const known = cities.some(c => c.id === profile.city);

  return (
    <>
      <label className="block">
        <span className={FIELD_LABEL_CLASS}>Область</span>
        <select value={region ?? ''} className={FIELD_CLASS}
          onChange={e => { setRegion(Number(e.target.value) || null); setCities([]); onChange(null, ''); }}>
          <option value="">Оберіть область</option>
          {regions.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}
        </select>
      </label>
      {region && (
        <>
          <label className="block">
            <span className={FIELD_LABEL_CLASS}>Пошук населеного пункту</span>
            <input value={query} onChange={e => setQuery(e.target.value)} className={FIELD_CLASS} />
          </label>
          <label className="block">
            <span className={FIELD_LABEL_CLASS}>Місто</span>
            <select value={profile.city ?? ''} className={FIELD_CLASS}
              onChange={e => {
                const id = Number(e.target.value) || null;
                onChange(id, cities.find(c => c.id === id)?.name ?? '');
              }}>
              <option value="">Оберіть місто</option>
              {profile.city && !known && <option value={profile.city}>{profile.city_name}</option>}
              {cities.map(c => (
                <option key={c.id} value={c.id}>{c.name}{c.district_name ? ` (${c.district_name})` : ''}</option>
              ))}
            </select>
          </label>
        </>
      )}
      {failed && <p role="alert" className="text-sm text-destructive">Не вдалося завантажити список міст.</p>}
    </>
  );
}

function PhotosStep({ profile, busy, onAdd, onDelete }: {
  profile: MyProfile;
  busy: boolean;
  onAdd: (file: File, caption: string) => void;
  onDelete: (id: number) => void;
}) {
  const [caption, setCaption] = useState('');
  return (
    <>
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {profile.photos.map(photo => (
          <li key={photo.id} className="space-y-1">
            <div className="relative aspect-square overflow-hidden rounded-lg bg-secondary">
              <Image src={photo.thumbnail} alt={photo.caption || 'Фото роботи'} fill sizes="200px" className="object-cover" />
            </div>
            {photo.caption && <p className="text-xs text-muted-foreground">{photo.caption}</p>}
            <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => onDelete(photo.id)}>
              Видалити
            </Button>
          </li>
        ))}
      </ul>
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
