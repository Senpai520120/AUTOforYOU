'use client';
import { trackEvent } from '@/lib/analytics';
import { useCallback, useId, useRef, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { localApi } from '@/api/local';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import { isEmailNotVerified } from '@/lib/email-verify';
import { useAuth } from '@/lib/auth-context';
import PhoneVerifyTelegram from '@/components/PhoneVerifyTelegram';
import { CityOption, LocalConfig, LocalListing } from '@/lib/types';
import CityAutocomplete from './CityAutocomplete';
import { ApiError, getErrorMessage } from '@/lib/errors';
import { getAttribution } from '@/lib/attribution';
import ErrorState from '@/components/ui/ErrorState';
import LoadingState from '@/components/ui/LoadingState';
import PhotoUploadBlock, { type PhotoUploadHandle } from './PhotoUploadBlock';
import UndoDelete from './UndoDelete';
import { BODY_LABELS, CONDITION_LABELS, FUEL_LABELS, POSTING_AS_DEALER, TRANSMISSION_LABELS, optionsOf } from '@/lib/labels';
import { checkPhotos, minPhotosError, photoHint } from './photo-limits';
import { useSiteConfig } from '@/lib/use-site-config';
import { focusFirstInvalid } from '@/lib/form-errors';
import Link from 'next/link';
import { Clock } from 'lucide-react';

export const SUBMIT_LABEL = 'Надіслати на модерацію';

/** Строк модерації з налаштувань сайту (годин); порожньо — рядок не показується, чисел у коді немає. */
export function moderationTermText(hours: number | null | undefined): string {
  return hours && hours > 0 ? `Орієнтовний строк модерації — до ${hours} год.` : '';
}

/** Поля з місцем для помилки у формі; решта ключів відповіді — у загальному блоці з назвою поля. */
const FIELD_LABELS: Record<string, string> = {
  make: 'Марка', model: 'Модель', year: 'Рік', mileage_km: 'Пробіг', engine_cc: "Об'єм двигуна",
  fuel_type: 'Тип палива', transmission: 'КПП', body_type: 'Тип кузова', condition: 'Стан',
  price: 'Ціна', currency: 'Валюта', price_type: 'Тип ціни', region: 'Область', city: 'Місто',
  description: 'Опис', contact_phone: 'Телефон', agreed_to_rules: 'Правила',
  legal_confirmed: 'Підтвердження',
  images: 'Фото',
};
const INLINE_FIELDS = new Set([
  'make', 'model', 'year', 'mileage_km', 'engine_cc', 'price', 'region', 'city',
  'description', 'contact_phone', 'agreed_to_rules', 'legal_confirmed',
]);

function joinMessages(v: unknown): string {
  if (Array.isArray(v)) return v.map(joinMessages).filter(Boolean).join(' ');
  if (v && typeof v === 'object') return Object.values(v as Record<string, unknown>).map(joinMessages).join(' ');
  return v == null ? '' : String(v);
}

/** 10-Q4: будь-яка відповідь з помилкою стає видимою — поле, загальний блок або текст статусу. */
function mapFormErrors(err: unknown): Record<string, string> {
  if (!(err instanceof ApiError)) return { _general: getErrorMessage(err) };
  if (err.status === 429) {
    // 8.5: причина сервера («Забагато нових оголошень…»), запасний текст — якщо її немає
    const detail = (err.data as { detail?: unknown } | null)?.detail;
    return { _general: typeof detail === 'string' && detail ? detail : 'Забагато спроб. Спробуйте за кілька хвилин' };
  }
  if (err.status >= 500) return { _general: getErrorMessage(err) };
  const data = err.data;
  if (Array.isArray(data) || typeof data === 'string') {
    return { _general: joinMessages(data) || getErrorMessage(err) };
  }
  if (!data || typeof data !== 'object') return { _general: getErrorMessage(err) };
  const mapped: Record<string, string> = {};
  const general: string[] = [];
  for (const [k, v] of Object.entries(data as Record<string, unknown>)) {
    const text = joinMessages(v);
    if (!text) continue;
    if (INLINE_FIELDS.has(k)) mapped[k] = text;
    else if (k === 'detail' || k === 'non_field_errors') general.push(text);
    else general.push(`${FIELD_LABELS[k] ?? k}: ${text}`);
  }
  if (general.length) mapped._general = general.join(' ');
  if (!Object.keys(mapped).length) mapped._general = getErrorMessage(err);
  return mapped;
}

/** Лише поля, значення яких відрізняється від початкового (ціна — як число). */
function diffPayload(payload: Record<string, unknown>, initial: Partial<LocalListing>): Record<string, unknown> {
  const init = initial as Record<string, unknown>;
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(payload)) {
    const before = init[k];
    const same = k === 'price'
      ? Number(v) === Number(before)
      : String(v ?? '') === String(before ?? '');
    if (!same) out[k] = v;
  }
  return out;
}

/** Превью файлу: URL створюється один раз на файл і звільняється при видаленні/розмонтуванні. */
function FileThumb({ file, alt }: { file: File; alt: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(file);
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  if (!url) return null;
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={url} alt={alt} width={160} height={160} className="object-cover w-full h-full" />;
}

function CreateModePhotoPicker({ config, onChange }: { config: LocalConfig; onChange: (files: File[]) => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const [removed, setRemoved] = useState<{ file: File; index: number; key: number } | null>(null);
  const [error, setError] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  function handleChange(e: React.ChangeEvent<HTMLInputElement>) {
    const { accepted, error: checkError } = checkPhotos(Array.from(e.target.files ?? []), config, files.length);
    setError(checkError);
    apply([...files, ...accepted]);
    setRemoved(null); // the freed place may be taken, so the undo could exceed the limit
    e.target.value = '';
  }

  function apply(next: File[]) {
    setFiles(next);
    onChange(next);
  }

  function remove(index: number) {
    setRemoved(prev => ({ file: files[index], index, key: (prev?.key ?? 0) + 1 }));
    apply(files.filter((_, i) => i !== index));
  }

  function undo() {
    if (!removed) return;
    apply(files.toSpliced(removed.index, 0, removed.file));
    setRemoved(null);
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={files.length >= config.max_photos}
          className="text-sm bg-link/10 hover:bg-link/20 disabled:opacity-50 text-link border border-link/30 rounded-lg px-3 py-1.5 transition-colors"
        >
          + Вибрати фото
        </button>
        <span className="text-xs text-muted-foreground">{photoHint(config, files.length)}</span>
        <input ref={inputRef} type="file" accept={config.allowed_types.join(',')} multiple className="hidden" onChange={handleChange} />
      </div>
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
      <UndoDelete itemKey={removed?.key ?? null} onUndo={undo} />
      {files.length > 0 && (
        <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
          {files.map((f, i) => (
            <div key={i} className="relative group aspect-square rounded-lg overflow-hidden border border-border bg-muted">
              <FileThumb file={f} alt={`Фото ${i + 1} з ${files.length}`} />
              {i === 0 && (
                <span className="absolute top-1 left-1 bg-primary text-primary-foreground text-[10px] font-medium px-1.5 py-0.5 rounded">Головне</span>
              )}
              <button
                type="button"
                onClick={() => remove(i)}
                className="absolute top-1 right-1 bg-card/90 hover:bg-card text-destructive text-xs font-medium w-8 h-8 rounded-full flex items-center justify-center opacity-100 sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100 transition-opacity"
                aria-label="Видалити фото"
              >
                ✕
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

interface Props {
  initial?: Partial<LocalListing>;
  listingId?: number;
}

export default function LocalListingForm({ initial, listingId }: Props) {
  const router = useRouter();
  const baseId = useId();
  const fid = (k: string) => `${baseId}-${k}`;
  const isEdit = !!listingId;

  const [regionsLoaded, setRegionsLoaded] = useState(false);
  const [regionsError, setRegionsError] = useState<unknown>(null);
  const [config, setConfig] = useState<LocalConfig | null>(null);

  const [make, setMake] = useState(initial?.make ?? '');
  const [model, setModel] = useState(initial?.model ?? '');
  const [year, setYear] = useState(String(initial?.year ?? ''));
  const [mileageKm, setMileageKm] = useState(String(initial?.mileage_km ?? ''));
  const [engineCc, setEngineCc] = useState(String(initial?.engine_cc ?? ''));
  const [fuelType, setFuelType] = useState(initial?.fuel_type ?? 'petrol');
  const [transmission, setTransmission] = useState(initial?.transmission ?? 'auto');
  const [bodyType, setBodyType] = useState(initial?.body_type ?? 'sedan');
  const [condition, setCondition] = useState(initial?.condition ?? 'used');
  const [price, setPrice] = useState(String(initial?.price ?? ''));
  const [currency, setCurrency] = useState(initial?.currency ?? 'UAH');
  const [priceType, setPriceType] = useState(initial?.price_type ?? 'fixed');
  const [region, setRegion] = useState(String(initial?.region ?? ''));
  const [city, setCity] = useState(String(initial?.city ?? ''));
  // 8.2: населений пункт обирається пошуком; область підставляється з обраного пункту.
  const [cityOption, setCityOption] = useState<CityOption | null>(
    initial?.city && initial.city_name
      ? {
        id: initial.city, name: initial.city_name, region: initial.region ?? 0,
        region_name: initial.region_name ?? '', district_name: '',
        label: [initial.city_name, initial.region_name].filter(Boolean).join(' · '),
      }
      : null,
  );
  const [description, setDescription] = useState(initial?.description ?? '');
  const [contactPhone, setContactPhone] = useState(initial?.contact_phone ?? '');
  const [agreedToRules, setAgreedToRules] = useState(false);
  // 8.5 (N6.1): окрема відмітка «не в розшуку, не в заставі, документи є» — без неї подача не відправляється.
  const [legalConfirmed, setLegalConfirmed] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  const [vin, setVin] = useState('');
  const [vinLoading, setVinLoading] = useState(false);
  const [vinError, setVinError] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const { user: authUser, refreshUser } = useAuth();
  const descriptionMax = config?.description_max ?? 0;
  const descriptionTooLong = descriptionMax > 0 && description.length > descriptionMax;
  const [needPhone, setNeedPhone] = useState(false);
  const phoneLocked = !!(authUser?.phone_verified && authUser?.verified_phone);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const siteConfig = useSiteConfig();
  const moderationTerm = moderationTermText(siteConfig?.listing_moderation_hours);
  const formRef = useRef<HTMLFormElement>(null);
  const photosRef = useRef<PhotoUploadHandle>(null);
  const [focusTick, setFocusTick] = useState(0);
  // Після відповіді сервера з помилками фокус іде на перше помилкове поле (як у LeadForm, 10.12).
  useEffect(() => {
    if (focusTick) focusFirstInvalid(formRef.current);
  }, [focusTick]);
  const [notVerified, setNotVerified] = useState(false);

  // photo upload: in edit mode listingId is known upfront; in create mode we get it after creation
  const [createdListingId, setCreatedListingId] = useState<number | null>(listingId ?? null);
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [photoError, setPhotoError] = useState('');

  const loadRegions = useCallback(() => {
    setRegionsError(null);
    setRegionsLoaded(false);
    void localApi.config()
      .then(setConfig)
      .catch(setRegionsError)
      .finally(() => setRegionsLoaded(true));
  }, []);

  useEffect(() => {
    loadRegions();
  }, [loadRegions]);

  async function handleVinPrefill() {
    if (vin.length !== 17) { setVinError('VIN має бути 17 символів'); return; }
    setVinLoading(true);
    setVinError('');
    try {
      const data = await localApi.vinPrefill(vin);
      if (data.error) { setVinError(`Помилка VIN: ${data.error}`); return; }
      if (data.make) setMake(data.make);
      if (data.model) setModel(data.model);
      if (data.year) setYear(String(data.year));
      if (data.engine_cc) setEngineCc(String(data.engine_cc));
      if (data.fuel_type) setFuelType(data.fuel_type as typeof fuelType);
    } catch {
      setVinError('Не вдалося отримати дані VIN. Спробуйте ще.');
    } finally {
      setVinLoading(false);
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!cityOption) {
      setErrors({ city: 'Оберіть населений пункт зі списку' });
      setFocusTick(t => t + 1);
      return;
    }
    // 8.4: нове оголошення без мінімуму фото не відправляється (на модерації його не схвалять).
    const photosMissing = !isEdit && config ? minPhotosError(config, pendingFiles.length) : null;
    if (photosMissing) {
      setPhotoError(photosMissing);
      return;
    }
    setSubmitting(true);
    setErrors({});
    setNotVerified(false);
    const payload: Record<string, unknown> = {
      make, model, year: Number(year), mileage_km: Number(mileageKm),
      engine_cc: engineCc ? Number(engineCc) : null,
      fuel_type: fuelType, transmission, body_type: bodyType, condition,
      price, currency, price_type: priceType,
      region: Number(region), city: Number(city),
      description,
    };
    // 10.23: телефон підставляє сервер (підтверджений номер) — поле лише для читання, у запит не йде
    if (!authUser?.phone_verified) payload.contact_phone = contactPhone;
    try {
      if (isEdit) {
        if (photosRef.current && !(await photosRef.current.flush())) return; // the reason is shown at the photos
        // 10-Q3: лише змінені поля — незмінене не відправляє оголошення на повторну модерацію.
        const changed = diffPayload(payload, initial ?? {});
        if (Object.keys(changed).length) await localApi.update(listingId, changed);
        router.push(`/local/${listingId}`);
      } else {
        const attribution = getAttribution();
        const created = await localApi.create({
          ...payload,
          agreed_to_rules: agreedToRules,
          legal_confirmed: legalConfirmed,
          ...(Object.keys(attribution).length ? { attribution } : {}),
        });
        setCreatedListingId(created.id);
        trackEvent('listing_submit', { source: 'listing' });
        if (pendingFiles.length > 0) {
          try {
            await localApi.uploadImages(created.id, pendingFiles);
          } catch (err: unknown) {
            // 10-Q5: причина сервера (тип, розмір, ліміт) — на екрані успіху, не перекривається.
            const text = err instanceof ApiError && err.status < 500
              ? Object.values(mapFormErrors(err)).join(' ')
              : getErrorMessage(err);
            setPhotoError(`Оголошення створено, але фото не завантажились: ${text}`);
          }
        }
        setSubmitted(true);
        return;
      }
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 403
        && (err.data as { code?: string } | null)?.code === 'phone_not_verified') {
        setNeedPhone(true);
        return;
      }
      if (isEmailNotVerified(err)) {
        setNotVerified(true);
        return;
      }
      setErrors(mapFormErrors(err));
      setFocusTick(t => t + 1);
    } finally {
      setSubmitting(false);
    }
  }

  // Чому кнопка неактивна (видимий текст, пов'язаний через aria-describedby, як у LeadForm).
  const blockedReason = submitting ? ''
    : descriptionTooLong ? `Щоб надіслати, скоротіть опис до ${descriptionMax} символів.`
    : isEdit || (agreedToRules && legalConfirmed) ? ''
    : !agreedToRules && !legalConfirmed ? 'Щоб надіслати, поставте обидві позначки вище.'
    : !agreedToRules ? 'Щоб надіслати, погодьтеся з правилами розміщення.'
    : 'Щоб надіслати, підтвердьте, що авто не в розшуку і не в заставі.';

  const inputCls = 'w-full border border-border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring';
  const labelCls = 'block text-sm font-medium text-foreground mb-1';
  const errCls = 'text-xs text-destructive mt-1';

  if (submitted) {
    return (
      <div className="bg-link/10 border border-link/30 rounded-2xl p-8 text-center max-w-md mx-auto">
        <Clock className="mx-auto mb-4 size-8 text-link" strokeWidth={1.5} aria-hidden="true" />
        <h2 className="text-xl font-medium text-foreground mb-2">Оголошення надіслано на модерацію</h2>
        <p className="text-sm text-link mb-4">
          Ми перевіримо оголошення і опублікуємо його незабаром. Ви отримаєте сповіщення.
        </p>
        {moderationTerm && <p data-testid="moderation-term" className="text-sm text-link mb-4">{moderationTerm}</p>}
        {photoError && (
          <div role="alert" className="bg-warning/15 border border-warning text-foreground rounded-lg p-3 text-sm mb-4 text-left">
            <p>{photoError}</p>
            {createdListingId && (
              <a href={`/local/${createdListingId}/edit`} className="underline font-medium">Додати фото</a>
            )}
          </div>
        )}
        <a href="/me/local-listings" className="text-link underline text-sm">
          Переглянути мої оголошення →
        </a>
      </div>
    );
  }

  // Без списку областей форма не відправиться: показуємо помилку з повтором, а не порожній select.
  if (regionsError) return <ErrorState error={regionsError} onRetry={loadRegions} />;
  if (!regionsLoaded || !config) return <LoadingState />;
  // 4.10: нове оголошення — лише з підтвердженим телефоном (staff/адмін не блокуються, як і на сервері).
  if (!isEdit && (needPhone || (authUser && !authUser.phone_verified && !authUser.is_staff && !authUser.is_admin_role))) {
    return <PhoneVerifyTelegram onCheck={async () => { await refreshUser(); setNeedPhone(false); }} />;
  }
  if (!isEdit && !config.posting_open) {
    return (
      <div role="status" className="bg-muted border border-border rounded-2xl p-8 text-center">
        <p className="text-foreground">
          Подача оголошень поки доступна лише за запрошенням. Напишіть нам — ми додамо ваше оголошення.
        </p>
      </div>
    );
  }

  return (
    <form ref={formRef} onSubmit={handleSubmit} className="space-y-6 max-w-2xl">
      {/* VIN prefill */}
      {!isEdit && (
        <div className="bg-warning/15 border border-warning rounded-xl p-4">
          <p className="text-sm font-medium text-foreground mb-2">Автозаповнення за VIN (безкоштовно)</p>
          <div className="flex gap-2">
            <input
              className={inputCls + ' flex-1 font-mono uppercase'}
              aria-label="VIN"
              placeholder="Введіть 17-значний VIN"
              value={vin}
              onChange={e => setVin(e.target.value.toUpperCase())}
              maxLength={17}
            />
            <button
              type="button"
              onClick={handleVinPrefill}
              disabled={vinLoading}
              className="bg-accent hover:bg-accent/90 disabled:opacity-60 text-accent-foreground font-medium px-4 py-2 rounded-lg text-sm transition-colors"
            >
              {vinLoading ? 'Завантаження...' : 'Заповнити за VIN'}
            </button>
          </div>
          {vinError && <p role="alert" className={errCls}>{vinError}</p>}
        </div>
      )}

      {notVerified && <EmailNotVerified />}

      {errors._general && (
        <div className="bg-destructive/10 border border-destructive/40 rounded-lg p-3 text-sm text-destructive" role="alert">
          {errors._general}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <label htmlFor={fid('make')} className={labelCls}>Марка *</label>
          <input id={fid('make')} aria-invalid={!!errors.make} aria-describedby={errors.make ? fid('err-make') : undefined} className={inputCls} value={make} onChange={e => setMake(e.target.value)} required placeholder="Toyota" />
          {errors.make && <p id={fid('err-make')} role="alert" className={errCls}>{errors.make}</p>}
        </div>
        <div>
          <label htmlFor={fid('model')} className={labelCls}>Модель *</label>
          <input id={fid('model')} aria-invalid={!!errors.model} aria-describedby={errors.model ? fid('err-model') : undefined} className={inputCls} value={model} onChange={e => setModel(e.target.value)} required placeholder="Camry" />
          {errors.model && <p id={fid('err-model')} role="alert" className={errCls}>{errors.model}</p>}
        </div>
        <div>
          <label htmlFor={fid('year')} className={labelCls}>Рік *</label>
          <input id={fid('year')} aria-invalid={!!errors.year} aria-describedby={errors.year ? fid('err-year') : undefined} className={inputCls} type="number" value={year} onChange={e => setYear(e.target.value)} required placeholder="2020" min={1900} max={new Date().getFullYear() + 1} />
          {errors.year && <p id={fid('err-year')} role="alert" className={errCls}>{errors.year}</p>}
        </div>
        <div>
          <label htmlFor={fid('mileage_km')} className={labelCls}>Пробіг, км *</label>
          <input id={fid('mileage_km')} aria-invalid={!!errors.mileage_km} aria-describedby={errors.mileage_km ? fid('err-mileage_km') : undefined} className={inputCls} type="number" value={mileageKm} onChange={e => setMileageKm(e.target.value)} required placeholder="50000" min={0} />
          {errors.mileage_km && <p id={fid('err-mileage_km')} role="alert" className={errCls}>{errors.mileage_km}</p>}
        </div>
        <div>
          <label htmlFor={fid('engine_cc')} className={labelCls}>Об&apos;єм двигуна, куб.см</label>
          <input id={fid('engine_cc')} aria-invalid={!!errors.engine_cc} aria-describedby={errors.engine_cc ? fid('err-engine_cc') : undefined} className={inputCls} type="number" value={engineCc} onChange={e => setEngineCc(e.target.value)} placeholder="2000" min={0} />
          {errors.engine_cc && <p id={fid('err-engine_cc')} role="alert" className={errCls}>{errors.engine_cc}</p>}
        </div>
        <div>
          <label htmlFor={fid('fuel_type')} className={labelCls}>Тип палива *</label>
          <select id={fid('fuel_type')} className={inputCls} value={fuelType} onChange={e => setFuelType(e.target.value as typeof fuelType)} required>
            {optionsOf(FUEL_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('transmission')} className={labelCls}>КПП *</label>
          <select id={fid('transmission')} className={inputCls} value={transmission} onChange={e => setTransmission(e.target.value as typeof transmission)} required>
            {optionsOf(TRANSMISSION_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('body_type')} className={labelCls}>Тип кузова *</label>
          <select id={fid('body_type')} className={inputCls} value={bodyType} onChange={e => setBodyType(e.target.value as typeof bodyType)} required>
            {optionsOf(BODY_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('condition')} className={labelCls}>Стан *</label>
          <select id={fid('condition')} className={inputCls} value={condition} onChange={e => setCondition(e.target.value as typeof condition)} required>
            {optionsOf(CONDITION_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="sm:col-span-2">
          <label htmlFor={fid('price')} className={labelCls}>Ціна *</label>
          <input id={fid('price')} aria-invalid={!!errors.price} aria-describedby={errors.price ? fid('err-price') : undefined} className={inputCls} type="number" value={price} onChange={e => setPrice(e.target.value)} required placeholder="500000" min={0} />
          {errors.price && <p id={fid('err-price')} role="alert" className={errCls}>{errors.price}</p>}
        </div>
        <div>
          <label htmlFor={fid('currency')} className={labelCls}>Валюта</label>
          <select id={fid('currency')} className={inputCls} value={currency} onChange={e => setCurrency(e.target.value as typeof currency)}>
            <option value="UAH">UAH</option>
            <option value="USD">USD</option>
            <option value="EUR">EUR</option>
          </select>
        </div>
        <div className="sm:col-span-3">
          <span id={fid('price_type')} className={labelCls}>Тип ціни</span>
          <div role="radiogroup" aria-labelledby={fid('price_type')} className="flex gap-4">
            <label className="flex items-center gap-2 text-sm cursor-pointer">
              <input type="radio" value="fixed" checked={priceType === 'fixed'} onChange={() => setPriceType('fixed')} /> Фіксована
            </label>
            <label className="flex items-center gap-2 text-sm cursor-pointer">
              <input type="radio" value="negotiable" checked={priceType === 'negotiable'} onChange={() => setPriceType('negotiable')} /> Торг
            </label>
          </div>
        </div>
      </div>

      <div>
        <CityAutocomplete
          id={fid('city')}
          label="Населений пункт *"
          labelClassName={labelCls}
          inputClassName={inputCls}
          value={cityOption}
          required
          minChars={config.city_search_min_chars ?? 2}
          limit={config.city_search_limit ?? 20}
          error={errors.city || errors.region}
          onChange={(opt) => {
            setCityOption(opt);
            setCity(opt ? String(opt.id) : '');
            setRegion(opt ? String(opt.region) : '');
          }}
        />
      </div>

      {/* Photo block — edit mode: immediate upload; create mode: buffer until submit */}
      <div>
        <span className={labelCls}>Фото</span>
        {isEdit && createdListingId ? (
          <PhotoUploadBlock
            ref={photosRef}
            listingId={createdListingId}
            config={config}
            initial={(initial as LocalListing | undefined)?.images ?? []}
          />
        ) : (
          <CreateModePhotoPicker config={config} onChange={setPendingFiles} />
        )}
        {photoError && <p role="alert" className="text-xs text-destructive mt-1">{photoError}</p>}
      </div>

      <div>
        <label htmlFor={fid('description')} className={labelCls}>Опис</label>
        <textarea id={fid('description')}
          className={inputCls}
          rows={5}
          value={description}
          onChange={e => setDescription(e.target.value)}
          aria-invalid={!!errors.description || descriptionTooLong}
          aria-describedby={[errors.description ? fid('err-description') : '', fid('desc-count')].filter(Boolean).join(' ')}
          placeholder="Розкажіть детальніше про автомобіль..."
        />
        {/* 8.5: ліміт довжини з /local/config/ (description_max), лічильник «N / max» */}
        {descriptionMax > 0 && (
          <p id={fid('desc-count')} data-testid="description-counter"
            className={`text-xs mt-1 text-right ${descriptionTooLong ? 'text-destructive font-medium' : 'text-muted-foreground'}`}>
            {description.length} / {descriptionMax}
          </p>
        )}
        {descriptionTooLong && !errors.description && (
          <p role="alert" className={errCls}>Опис не довше {descriptionMax} символів.</p>
        )}
        {errors.description && <p id={fid('err-description')} role="alert" className={errCls}>{errors.description}</p>}
      </div>

      <div>
        <label htmlFor={fid('contact_phone')} className={labelCls}>Контактний телефон</label>
        <input id={fid('contact_phone')}
          className={inputCls}
          type="tel"
          autoComplete="tel"
          value={phoneLocked ? (authUser?.verified_phone ?? '') : contactPhone}
          onChange={e => setContactPhone(e.target.value)}
          readOnly={phoneLocked}
          aria-invalid={!!errors.contact_phone}
          aria-describedby={errors.contact_phone ? fid('err-contact_phone') : undefined}
          placeholder="+380501234567"
        />
        {errors.contact_phone && <p id={fid('err-contact_phone')} role="alert" className={errCls}>{errors.contact_phone}</p>}
        <p data-testid="phone-hint" className="text-xs text-muted-foreground mt-1">
          {phoneLocked ? (
            <>
              Номер з вашого підтвердженого Telegram. Щоб змінити його, надішліть боту команду /unlink і підтвердіть
              новий номер у розділі <Link href="/me/telegram" className="text-link underline">«Telegram»</Link> кабінету.
            </>
          ) : (
            <>
              Номер не підтверджено. Підтвердіть його через Telegram у розділі{' '}
              <Link href="/me/telegram" className="text-link underline">«Telegram»</Link> кабінету —
              тоді він підставиться автоматично.
            </>
          )}
        </p>
      </div>

      {!isEdit && (
        <div>
          <label className="flex items-start gap-3 cursor-pointer">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 rounded border-input text-link"
              checked={agreedToRules}
              onChange={e => setAgreedToRules(e.target.checked)}
              required
            />
            <span className="text-sm text-foreground">
              Погоджуюсь з{' '}
              <a href="/rules" target="_blank" className="text-link underline">
                правилами розміщення оголошень
              </a>{' '}
              та{' '}
              <a href="/terms" target="_blank" className="text-link underline">
                умовами використання
              </a>
            </span>
          </label>
          {errors.agreed_to_rules && <p id={fid('err-agreed_to_rules')} role="alert" className={errCls}>{errors.agreed_to_rules}</p>}
          <label className="mt-3 flex items-start gap-3 cursor-pointer">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 rounded border-input text-link"
              checked={legalConfirmed}
              onChange={e => setLegalConfirmed(e.target.checked)}
              aria-describedby={errors.legal_confirmed ? fid('err-legal_confirmed') : undefined}
              required
            />
            <span className="text-sm text-foreground">
              Авто не в розшуку, не в заставі, документи в наявності{' '}
              (<a href="/rules#forbidden" target="_blank" className="text-link underline">що забороняється</a>)
            </span>
          </label>
          {errors.legal_confirmed && <p id={fid('err-legal_confirmed')} role="alert" className={errCls}>{errors.legal_confirmed}</p>}
        </div>
      )}

      {/* 8.6: тип продавця визначає сервер (дилер — лише верифікований), вибору у формі немає. */}
      {authUser?.is_verified_dealer && (
        <p data-testid="posting-as-dealer" className="text-sm text-foreground bg-link/10 border border-link/30 rounded-lg px-3 py-2">
          ✓ {POSTING_AS_DEALER}
        </p>
      )}

      {!isEdit && moderationTerm && (
        <p data-testid="moderation-term" className="text-sm text-muted-foreground">{moderationTerm}</p>
      )}
      <div className="flex gap-3 pt-2">
        <button
          type="submit"
          disabled={submitting || !!blockedReason}
          aria-describedby={blockedReason ? fid('submit-hint') : undefined}
          className="bg-primary hover:bg-primary/90 disabled:opacity-60 text-primary-foreground font-medium px-8 py-3 rounded-lg transition-colors"
        >
          {submitting ? 'Збереження...' : isEdit ? 'Зберегти зміни' : SUBMIT_LABEL}
        </button>
        <button
          type="button"
          onClick={() => router.back()}
          className="border border-input hover:bg-muted text-muted-foreground px-6 py-3 rounded-lg transition-colors"
        >
          Скасувати
        </button>
      </div>
      {blockedReason && (
        <p id={fid('submit-hint')} data-testid="submit-hint" className="text-sm text-muted-foreground -mt-2">{blockedReason}</p>
      )}
    </form>
  );
}
