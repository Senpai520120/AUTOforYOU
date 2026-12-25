'use client';
import { trackEvent } from '@/lib/analytics';
import { useCallback, useId, useRef, useEffect, useState, useSyncExternalStore } from 'react';
import { useRouter } from 'next/navigation';
import { localApi } from '@/api/local';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import { isEmailNotVerified } from '@/lib/email-verify';
import { useAuth } from '@/lib/auth-context';
import PhoneInput from '@/components/forms/PhoneInput';
import PhoneVerifyTelegram from '@/components/PhoneVerifyTelegram';
import { CityOption, LocalConfig, LocalListing } from '@/lib/types';
import CityAutocomplete from './CityAutocomplete';
import MakeModelSelect, { useMakes, useModels, type MakeModel } from './MakeModelSelect';
import { ApiError, getErrorMessage } from '@/lib/errors';
import { getAttribution } from '@/lib/attribution';
import { hasAnalyticsConsent, openConsentSettings, subscribeConsent } from '@/lib/consent';
import { clearListingDraft, saveListingDraft } from '@/lib/listing-draft';
import ErrorState from '@/components/ui/ErrorState';
import LoadingState from '@/components/ui/LoadingState';
import PhotoUploadBlock, { type PhotoUploadHandle } from './PhotoUploadBlock';
import UndoDelete from './UndoDelete';
import FormSteps from '@/components/forms/FormSteps';
import { BODY_LABELS, COLOR_LABELS, CONDITION_LABELS, DOOR_COUNTS, DOORS_LABEL, DRIVE_LABELS, FUEL_LABELS, IMPORT_ORIGIN_LABELS, POSTING_AS_DEALER, TRANSMISSION_LABELS, moderationTermText, optionsOf, powerLabel, type ImportOrigin } from '@/lib/labels';
import { ENGINE_VOLUME_ERROR, isEngineVolume, volumeOfCc, volumeOfText } from '@/lib/engine-volume';
import { FIELD_CLASS } from './field-classes';
import { checkPhotos, minPhotosError, photoHint } from './photo-limits';
import { supportContact } from '@/lib/support-contact';
import { useSiteConfig } from '@/lib/use-site-config';
import { focusFirstInvalid } from '@/lib/form-errors';
import { focusOnMount } from '@/lib/focus';
import Link from 'next/link';
import { Clock } from 'lucide-react';
import NumberInput from '@/components/forms/NumberInput';
import { editableNumber } from '@/lib/number-input';

export const SUBMIT_LABEL = 'Надіслати на модерацію';

/** Поля з місцем для помилки у формі; решта ключів відповіді — у загальному блоці з назвою поля. */
const FIELD_LABELS: Record<string, string> = {
  make: 'Марка', model: 'Модель', make_id: 'Марка', model_id: 'Модель', year: 'Рік', mileage_km: 'Пробіг', engine_cc: "Об'єм двигуна",
  import_origin: 'Звідки пригнано', vin: 'VIN', auction_history_url: 'Лот аукціону', doors: DOORS_LABEL,
  plate_number: 'Держномер', engine_power_hp: 'Потужність', was_taxi: 'Таксі', owners_count: 'Кількість власників',
  exchange: 'Обмін', exchange_note: 'Побажання щодо обміну',
  drive_type: 'Привід', color: 'Колір', customs_cleared: 'Розмитнений', accident: 'Після ДТП',
  fuel_type: 'Тип палива', transmission: 'КПП', body_type: 'Тип кузова', condition: 'Стан',
  price: 'Ціна', currency: 'Валюта', price_type: 'Тип ціни', region: 'Область', city: 'Місто',
  description: 'Опис', contact_phone: 'Телефон', agreed_to_rules: 'Правила',
  legal_confirmed: 'Підтвердження',
  images: 'Фото',
};
const INLINE_FIELDS = new Set([
  'make_id', 'model_id', 'year', 'mileage_km', 'engine_cc', 'price', 'region', 'city',
  'description', 'contact_phone', 'agreed_to_rules', 'legal_confirmed',
  'drive_type', 'color', 'customs_cleared', 'accident', 'vin', 'auction_history_url',
  'plate_number', 'engine_power_hp', 'owners_count', 'exchange_note',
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

/** The form keeps the files: this block goes away while the phone is being confirmed and must come back with them. */
function CreateModePhotoPicker({ config, files, onChange }: {
  config: LocalConfig; files: File[]; onChange: (files: File[]) => void;
}) {
  const [removed, setRemoved] = useState<{ file: File; index: number; key: number } | null>(null);
  const [error, setError] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  function handleChange(e: React.ChangeEvent<HTMLInputElement>) {
    const { accepted, error: checkError } = checkPhotos(Array.from(e.target.files ?? []), config, files.length);
    setError(checkError);
    onChange([...files, ...accepted]);
    setRemoved(null); // the freed place may be taken, so the undo could exceed the limit
    e.target.value = '';
  }

  function remove(index: number) {
    setRemoved(prev => ({ file: files[index], index, key: (prev?.key ?? 0) + 1 }));
    onChange(files.filter((_, i) => i !== index));
  }

  function undo() {
    if (!removed) return;
    onChange(files.toSpliced(removed.index, 0, removed.file));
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

// Mirrors REMODERATED_STATUSES of the backend: an edit of such an ad sends it to moderation again.
const REMODERATED_STATUSES = ['active', 'expired', 'hidden'];

interface Props {
  initial?: Partial<LocalListing>;
  listingId?: number;
}

export default function LocalListingForm({ initial, listingId }: Props) {
  const [step, setStep] = useState('car');
  const router = useRouter();
  const baseId = useId();
  const fid = (k: string) => `${baseId}-${k}`;
  const isEdit = !!listingId;

  const [regionsLoaded, setRegionsLoaded] = useState(false);
  const [regionsError, setRegionsError] = useState<unknown>(null);
  const [config, setConfig] = useState<LocalConfig | null>(null);

  const [car, setCar] = useState<MakeModel>({
    make: initial?.make ?? '', makeId: String(initial?.make_id ?? ''),
    model: initial?.model ?? '', modelId: String(initial?.model_id ?? ''),
  });
  const { makes, error: makesError, retry: retryMakes } = useMakes();
  const models = useModels(car.makeId);
  const [year, setYear] = useState(String(initial?.year ?? ''));
  const [mileageKm, setMileageKm] = useState(String(initial?.mileage_km ?? ''));
  const [engine, setEngine] = useState(() => volumeOfCc(initial?.engine_cc));
  const [fuelType, setFuelType] = useState(initial?.fuel_type ?? 'petrol');
  const [transmission, setTransmission] = useState(initial?.transmission ?? 'auto');
  const [bodyType, setBodyType] = useState(initial?.body_type ?? 'sedan');
  // A hint only: rare versions exist, so the seller has the last word.
  const usualBodies = models.find((m) => String(m.id) === car.modelId)?.usual_bodies ?? [];
  const unusualBody = usualBodies.length > 0 && bodyType !== 'other' && !usualBodies.includes(bodyType);
  const [doors, setDoors] = useState(String(initial?.doors ?? ''));
  const [condition, setCondition] = useState(initial?.condition ?? 'used');
  // 8.3: no default - the seller answers explicitly; an old listing may be saved without an answer.
  const [driveType, setDriveType] = useState(initial?.drive_type ?? '');
  const [color, setColor] = useState(initial?.color ?? '');
  const [customsCleared, setCustomsCleared] = useState(String(initial?.customs_cleared ?? ''));
  const [accident, setAccident] = useState(String(initial?.accident ?? ''));
  const [price, setPrice] = useState(editableNumber(initial?.price));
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

  // 4.11: one VIN for the autofill above and for the field of the listing
  const [vin, setVin] = useState(initial?.vin ?? '');
  const [origin, setOrigin] = useState<ImportOrigin | ''>(initial?.import_origin ?? (initial?.imported_from_usa ? 'usa' : ''));
  const [auctionUrl, setAuctionUrl] = useState(initial?.auction_history_url ?? '');
  // The link is about a car bought abroad; an older ad with a link and no origin keeps showing it.
  const showAuction = !!origin || (!!initial?.auction_history_url && !initial.import_origin);
  // 9.1: all optional; VIN and plate stay hidden unless the seller ticks them
  const [showVin, setShowVin] = useState(initial?.show_vin ?? false);
  const [plate, setPlate] = useState(initial?.plate_number ?? '');
  const [showPlate, setShowPlate] = useState(initial?.show_plate ?? false);
  const [powerHp, setPowerHp] = useState(String(initial?.engine_power_hp ?? ''));
  const [owners, setOwners] = useState(String(initial?.owners_count ?? ''));
  const [wasTaxi, setWasTaxi] = useState(String(initial?.was_taxi ?? ''));
  const [exchange, setExchange] = useState(String(initial?.exchange ?? ''));
  const [exchangeNote, setExchangeNote] = useState(initial?.exchange_note ?? '');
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
  const supportEmail = supportContact(siteConfig ?? null);
  const formRef = useRef<HTMLFormElement>(null);
  const photosRef = useRef<PhotoUploadHandle>(null);
  const [nothingChanged, setNothingChanged] = useState(false);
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

  // 9.12: the unfinished new ad is kept in this browser. No photos, phone or confirmations: they are given again.
  const draftUserId = !isEdit && createdListingId === null ? authUser?.id : undefined;
  const mayKeepDraft = useSyncExternalStore(subscribeConsent, hasAnalyticsConsent, () => false);
  const numberOrNone = (value: string) => (value ? Number(value) : undefined);
  const answerOrNone = (value: string) => (value ? value === 'true' : undefined);
  const draft = JSON.stringify({
    make: car.make, make_id: numberOrNone(car.makeId), model: car.model, model_id: numberOrNone(car.modelId),
    year: numberOrNone(year), mileage_km: numberOrNone(mileageKm), engine_cc: engine.cc ?? undefined,
    fuel_type: fuelType, transmission, body_type: bodyType, doors: numberOrNone(doors), condition,
    drive_type: driveType, color,
    customs_cleared: answerOrNone(customsCleared), accident: answerOrNone(accident),
    price, currency, price_type: priceType,
    region: numberOrNone(region), city: numberOrNone(city),
    city_name: cityOption?.name, region_name: cityOption?.region_name,
    description, vin, import_origin: origin, auction_history_url: auctionUrl,
    show_vin: showVin, plate_number: plate, show_plate: showPlate,
    engine_power_hp: numberOrNone(powerHp), owners_count: numberOrNone(owners),
    was_taxi: answerOrNone(wasTaxi), exchange: answerOrNone(exchange), exchange_note: exchangeNote,
  });
  useEffect(() => {
    if (draftUserId) saveListingDraft(draftUserId, JSON.parse(draft));
  }, [draftUserId, draft, mayKeepDraft]);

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

  // An error under a field goes away once the field is edited to a valid value; field ids are `fid(errorKey)`.
  function clearEditedError(e: React.FormEvent<HTMLFormElement>) {
    const el = e.target as HTMLInputElement;
    const key = el.id.replace(`${baseId}-`, '');
    if (!errors[key] || !el.validity.valid) return;
    const cc = key === 'engine_cc' ? volumeOfText(el.value).cc : null;
    if (cc !== null && !isEngineVolume(cc)) return;
    setErrors(prev => ({ ...prev, [key]: '' }));
  }

  async function handleVinPrefill() {
    if (vin.length !== 17) { setVinError('VIN має бути 17 символів'); return; }
    setVinLoading(true);
    setVinError('');
    try {
      const data = await localApi.vinPrefill(vin);
      if (data.error) { setVinError(`Помилка VIN: ${data.error}`); return; }
      // 8.1: only catalogue values are filled in; anything else the seller picks from the list
      if (data.make_id) {
        setCar({ make: '', makeId: String(data.make_id), model: '', modelId: String(data.model_id ?? '') });
      }
      if (!data.model_id) setVinError('Не вдалося визначити марку чи модель за VIN. Оберіть їх зі списку.');
      if (data.year) setYear(String(data.year));
      if (data.engine_cc) setEngine(volumeOfCc(data.engine_cc));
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
    // 8.1: make and model only from the catalogue; an untouched old listing keeps its text.
    const unchanged = isEdit && car.make === initial?.make && car.model === initial?.model;
    if (!unchanged && (!car.makeId || !car.modelId)) {
      setErrors(!car.makeId ? { make_id: 'Оберіть марку зі списку' } : { model_id: 'Оберіть модель зі списку' });
      setFocusTick(t => t + 1);
      return;
    }
    // a volume saved before the limits existed does not block the edit of the other fields
    if (engine.cc !== null && !(isEdit && engine.cc === initial?.engine_cc) && !isEngineVolume(engine.cc)) {
      setErrors({ engine_cc: ENGINE_VOLUME_ERROR });
      setFocusTick(t => t + 1);
      return;
    }
    // 8.4: нове оголошення без мінімуму фото не відправляється (на модерації його не схвалять).
    const photosMissing = !isEdit && config ? minPhotosError(config, pendingFiles.length) : null;
    if (photosMissing) {
      setErrors({});
      setPhotoError(photosMissing);
      setFocusTick(t => t + 1);
      return;
    }
    setSubmitting(true);
    setErrors({});
    setNothingChanged(false);
    setNotVerified(false);
    const payload: Record<string, unknown> = {
      ...(car.makeId && car.modelId ? { make_id: Number(car.makeId), model_id: Number(car.modelId) } : {}),
      year: Number(year), mileage_km: Number(mileageKm),
      engine_cc: engine.cc,
      fuel_type: fuelType, transmission, body_type: bodyType, condition,
      doors: doors ? Number(doors) : null,
      price, currency, price_type: priceType,
      region: Number(region), city: Number(city),
      description,
      import_origin: origin, vin, auction_history_url: showAuction ? auctionUrl : '',
      show_vin: showVin, plate_number: plate, show_plate: showPlate,
      engine_power_hp: powerHp ? Number(powerHp) : null,
      owners_count: owners ? Number(owners) : null,
      was_taxi: answerOrNone(wasTaxi) ?? null,
      exchange: answerOrNone(exchange) ?? null,
      exchange_note: exchange === 'true' ? exchangeNote : '',
      ...(driveType ? { drive_type: driveType } : {}),
      ...(color ? { color } : {}),
      ...(customsCleared ? { customs_cleared: customsCleared === 'true' } : {}),
      ...(accident ? { accident: accident === 'true' } : {}),
    };
    // 10.23: телефон підставляє сервер (підтверджений номер) — поле лише для читання, у запит не йде
    if (!authUser?.phone_verified) payload.contact_phone = contactPhone;
    try {
      if (isEdit) {
        if (photosRef.current && !(await photosRef.current.flush())) return; // the reason is shown at the photos
        // 10-Q3: лише змінені поля — незмінене не відправляє оголошення на повторну модерацію.
        const changed = diffPayload(payload, initial ?? {});
        if (Object.keys(changed).length) await localApi.update(listingId, changed);
        else if (initial?.status === 'rejected') {
          // Photos are saved by their own requests, and only an edit of the ad sends a rejected one to the moderator.
          if (!photosRef.current?.changed()) {
            setNothingChanged(true);
            return;
          }
          await localApi.update(listingId, { description });
        }
        // replace: «Back» from the ad must not return to the saved form
        router.replace(`/local/${listingId}`);
      } else {
        const attribution = getAttribution();
        const created = await localApi.create({
          ...payload,
          agreed_to_rules: agreedToRules,
          legal_confirmed: legalConfirmed,
          ...(Object.keys(attribution).length ? { attribution } : {}),
        });
        setCreatedListingId(created.id);
        if (authUser) clearListingDraft(authUser.id);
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
        setFocusTick(t => t + 1);
        return;
      }
      setErrors(mapFormErrors(err));
      setFocusTick(t => t + 1);
    } finally {
      setSubmitting(false);
    }
  }

  // 9.1: the server names only the seller's own ad with the same VIN
  const ownDuplicateId = /№(\d+)/.exec(errors.vin ?? '')?.[1];

  // Чому кнопка неактивна (видимий текст, пов'язаний через aria-describedby, як у LeadForm).
  const blockedReason = submitting ? ''
    : descriptionTooLong ? `Щоб надіслати, скоротіть опис до ${descriptionMax} символів.`
    : isEdit || (agreedToRules && legalConfirmed) ? ''
    : !agreedToRules && !legalConfirmed ? 'Щоб надіслати, поставте обидві позначки вище.'
    : !agreedToRules ? 'Щоб надіслати, погодьтеся з правилами розміщення.'
    : 'Щоб надіслати, підтвердьте, що авто не в розшуку і не в заставі.';

  const inputCls = 'w-full min-h-11 bg-card border border-input rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring';
  const labelCls = 'block text-sm font-medium text-foreground mb-1';
  const errCls = 'text-xs text-destructive mt-1';

  if (submitted) {
    return (
      <div className="bg-link/10 border border-link/30 rounded-2xl p-8 text-center max-w-md mx-auto">
        <Clock className="mx-auto mb-4 size-8 text-link" strokeWidth={1.5} aria-hidden="true" />
        <h2 ref={focusOnMount} tabIndex={-1} className="text-xl font-medium text-foreground mb-2 focus:outline-none">Оголошення надіслано на модерацію</h2>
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
  if (makesError) return <ErrorState error={makesError} onRetry={retryMakes} />;
  if (!regionsLoaded || !config || !makes) return <LoadingState />;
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

  if (!isEdit && makes.length === 0) {
    return (
      <div role="status" data-testid="catalog-empty" className="bg-muted border border-border rounded-2xl p-8 text-center">
        <p className="text-foreground">
          Подати оголошення зараз не можна: довідник марок і моделей ще не заповнений. Напишіть нам
          {supportEmail && (
            <> на <a href={`mailto:${supportEmail}`} className="text-link underline">{supportEmail}</a></>
          )}
          {' '}— ми додамо вашу марку.
        </p>
      </div>
    );
  }

  // Stages are shown for a new ad only: an edit goes straight to the field to change.
  const steps = [
    { key: 'car', label: 'Авто', done: [car.make, car.model, year, mileageKm, driveType, color, customsCleared, accident].every(Boolean) },
    { key: 'vin', label: 'VIN і пригін', done: !!vin || (!!origin && origin !== 'usa') },
    { key: 'price', label: 'Ціна і місто', done: !!price && !!city },
    { key: 'photos', label: 'Фото й опис', done: pendingFiles.length > 0 && !minPhotosError(config, pendingFiles.length) },
    { key: 'contact', label: 'Контакти й правила', done: agreedToRules && legalConfirmed },
  ].map((s) => ({ ...s, id: fid(`step-${s.key}`) }));
  const stepHeading = (key: string) => {
    const index = steps.findIndex((s) => s.key === key);
    return !isEdit && (
      <h2 id={steps[index].id} className="scroll-mt-4 text-base font-medium text-foreground">
        {index + 1}. {steps[index].label}
      </h2>
    );
  };
  const trackStep = (e: React.FocusEvent<HTMLFormElement>) => {
    const reached = e.target.closest<HTMLElement>('[data-step]')?.dataset.step;
    if (reached) setStep(reached);
  };

  return (
    <form ref={formRef} onSubmit={handleSubmit} onInput={clearEditedError} onFocus={trackStep} className="space-y-6 max-w-2xl">
      {!isEdit && <FormSteps steps={steps} current={step} />}

      {/* VIN prefill */}
      {!isEdit && (
        <div className="bg-warning/15 border border-warning rounded-xl p-4">
          <p className="text-sm font-medium text-foreground mb-2">Автозаповнення за VIN (безкоштовно)</p>
          <label htmlFor={fid('vin-prefill')} className={labelCls}>VIN-код для автозаповнення</label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              id={fid('vin-prefill')}
              className={FIELD_CLASS + ' font-mono uppercase sm:flex-1'}
              placeholder="17 символів із техпаспорта"
              value={vin}
              onChange={e => setVin(e.target.value.toUpperCase())}
              maxLength={17}
            />
            <button
              type="button"
              onClick={handleVinPrefill}
              disabled={vinLoading}
              className="min-h-11 bg-accent hover:bg-accent/90 disabled:opacity-60 text-accent-foreground font-medium px-4 py-2 rounded-lg text-sm transition-colors"
            >
              {vinLoading ? 'Завантаження...' : 'Заповнити за VIN'}
            </button>
          </div>
          {vinError && <p role="alert" className={errCls}>{vinError}</p>}
        </div>
      )}

      {config.sale_notice && (
        <p data-testid="sale-notice" className="rounded-lg border border-warning bg-warning/15 px-4 py-3 text-sm text-foreground whitespace-pre-line">
          {config.sale_notice}
        </p>
      )}

      {!isEdit && !mayKeepDraft && (
        <p data-testid="draft-consent-note" className="text-sm text-muted-foreground">
          Чернетка не зберігається: якщо закрити сторінку, заповнене зникне. Щоб зберігати її в цьому браузері,
          оберіть «Прийняти всі» в{' '}
          <button type="button" onClick={openConsentSettings} className="text-link underline">налаштуваннях cookie</button>.
        </p>
      )}

      {notVerified && <div data-form-error tabIndex={-1} className="focus:outline-none"><EmailNotVerified /></div>}

      {errors._general && (
        <div data-form-error tabIndex={-1} className="bg-destructive/10 border border-destructive/40 rounded-lg p-3 text-sm text-destructive" role="alert">
          {errors._general}
        </div>
      )}

      {stepHeading('car')}
      <div data-step="car" className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <MakeModelSelect
          value={car}
          onChange={setCar}
          makes={makes}
          models={models}
          required
          labelClassName={labelCls}
          errors={{ make: errors.make_id, model: errors.model_id }}
        />
        <div>
          <label htmlFor={fid('year')} className={labelCls}>Рік *</label>
          <input id={fid('year')} aria-invalid={!!errors.year} aria-describedby={errors.year ? fid('err-year') : undefined} className={inputCls} type="number" value={year} onChange={e => setYear(e.target.value)} required placeholder="2020" min={1900} max={new Date().getFullYear() + 1} />
          {errors.year && <p id={fid('err-year')} role="alert" className={errCls}>{errors.year}</p>}
        </div>
        <div>
          <label htmlFor={fid('mileage_km')} className={labelCls}>Пробіг, км *</label>
          <NumberInput plain integer id={fid('mileage_km')} aria-invalid={!!errors.mileage_km} aria-describedby={errors.mileage_km ? fid('err-mileage_km') : undefined} className={inputCls} value={mileageKm} onValueChange={setMileageKm} required placeholder="50000" min={0} max={config.mileage_max} />
          {errors.mileage_km && <p id={fid('err-mileage_km')} role="alert" className={errCls}>{errors.mileage_km}</p>}
        </div>
        <div>
          <label htmlFor={fid('engine_cc')} className={labelCls}>Об&apos;єм двигуна, л</label>
          <input id={fid('engine_cc')} aria-invalid={!!errors.engine_cc} aria-describedby={[errors.engine_cc ? fid('err-engine_cc') : '', fid('engine-hint')].filter(Boolean).join(' ')} className={inputCls} type="text" inputMode="decimal" value={engine.text} onChange={e => setEngine(volumeOfText(e.target.value))} placeholder="1,6" />
          <p id={fid('engine-hint')} className="text-xs text-muted-foreground mt-1">Наприклад, 1,6</p>
          {errors.engine_cc && <p id={fid('err-engine_cc')} role="alert" className={errCls}>{errors.engine_cc}</p>}
        </div>
        <div>
          <label htmlFor={fid('engine_power_hp')} className={labelCls}>Потужність, к.с.</label>
          <input id={fid('engine_power_hp')} aria-invalid={!!errors.engine_power_hp} aria-describedby={[errors.engine_power_hp ? fid('err-engine_power_hp') : '', Number(powerHp) > 0 ? fid('power-kw') : ''].filter(Boolean).join(' ') || undefined} className={inputCls} type="number" value={powerHp} onChange={e => setPowerHp(e.target.value)} placeholder="150" min={1} max={2000} />
          {Number(powerHp) > 0 && <p id={fid('power-kw')} className="text-xs text-muted-foreground mt-1">{powerLabel(Number(powerHp))}</p>}
          {errors.engine_power_hp && <p id={fid('err-engine_power_hp')} role="alert" className={errCls}>{errors.engine_power_hp}</p>}
        </div>
        <div>
          <label htmlFor={fid('owners_count')} className={labelCls}>Кількість власників</label>
          <input id={fid('owners_count')} aria-invalid={!!errors.owners_count} aria-describedby={errors.owners_count ? fid('err-owners_count') : undefined} className={inputCls} type="number" value={owners} onChange={e => setOwners(e.target.value)} placeholder="1" min={1} max={99} />
          {errors.owners_count && <p id={fid('err-owners_count')} role="alert" className={errCls}>{errors.owners_count}</p>}
        </div>
        {([
          ['was_taxi', 'Був у таксі', wasTaxi, setWasTaxi],
          ['exchange', 'Можливий обмін', exchange, setExchange],
        ] as const).map(([name, label, value, set]) => (
          <div key={name}>
            <label htmlFor={fid(name)} className={labelCls}>{label}</label>
            <select id={fid(name)} className={inputCls} value={value} onChange={e => set(e.target.value)}>
              <option value="">Не вказано</option>
              <option value="true">Так</option>
              <option value="false">Ні</option>
            </select>
          </div>
        ))}
        {exchange === 'true' && (
          <div className="sm:col-span-2">
            <label htmlFor={fid('exchange_note')} className={labelCls}>На що хочете обміняти (коротко)</label>
            <input id={fid('exchange_note')} aria-invalid={!!errors.exchange_note} aria-describedby={errors.exchange_note ? fid('err-exchange_note') : undefined} className={inputCls} value={exchangeNote} onChange={e => setExchangeNote(e.target.value)} maxLength={200} placeholder="Наприклад, на кросовер з доплатою" />
            {errors.exchange_note && <p id={fid('err-exchange_note')} role="alert" className={errCls}>{errors.exchange_note}</p>}
          </div>
        )}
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
          <select id={fid('body_type')} aria-describedby={unusualBody ? fid('body-hint') : undefined} className={inputCls} value={bodyType} onChange={e => setBodyType(e.target.value as typeof bodyType)} required>
            {optionsOf(BODY_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          <div role="status">
            {unusualBody && (
              <p id={fid('body-hint')} data-testid="body-hint" className="mt-1 text-sm text-foreground">
                За реєстром МВС {car.make} {car.model} майже не буває з кузовом «{BODY_LABELS[bodyType]}». Перевірте тип кузова.
              </p>
            )}
          </div>
        </div>
        <div>
          <label htmlFor={fid('doors')} className={labelCls}>{DOORS_LABEL}</label>
          <select id={fid('doors')} className={inputCls} value={doors} onChange={e => setDoors(e.target.value)}>
            <option value="">Не вказано</option>
            {DOOR_COUNTS.map(n => <option key={n} value={n}>{n}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('condition')} className={labelCls}>Стан *</label>
          <select id={fid('condition')} className={inputCls} value={condition} onChange={e => setCondition(e.target.value as typeof condition)} required>
            {optionsOf(CONDITION_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        {([
          ['drive_type', 'Привід', driveType, setDriveType, DRIVE_LABELS],
          ['color', 'Колір', color, setColor, COLOR_LABELS],
        ] as const).map(([name, label, value, set, dict]) => (
          <div key={name}>
            <label htmlFor={fid(name)} className={labelCls}>{label}{isEdit ? '' : ' *'}</label>
            <select id={fid(name)} className={inputCls} value={value} onChange={e => set(e.target.value)} required={!isEdit}
              aria-invalid={!!errors[name]} aria-describedby={errors[name] ? fid(`err-${name}`) : undefined}>
              <option value="">Оберіть зі списку</option>
              {optionsOf(dict).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
            {errors[name] && <p id={fid(`err-${name}`)} role="alert" className={errCls}>{errors[name]}</p>}
          </div>
        ))}
        {([
          ['customs_cleared', 'Розмитнений', customsCleared, setCustomsCleared],
          ['accident', 'Після ДТП', accident, setAccident],
        ] as const).map(([name, label, value, set]) => (
          <fieldset key={name}>
            <legend className={labelCls}>{label}{isEdit ? '' : ' *'}</legend>
            <div className="flex gap-4">
              {[['true', 'Так'], ['false', 'Ні']].map(([option, text]) => (
                <label key={option} className="flex min-h-11 items-center gap-2 text-sm cursor-pointer">
                  <input type="radio" name={fid(name)} value={option} checked={value === option}
                    onChange={() => set(option)} required={!isEdit} /> {text}
                </label>
              ))}
            </div>
            {errors[name] && <p role="alert" className={errCls}>{errors[name]}</p>}
          </fieldset>
        ))}
      </div>

      {stepHeading('vin')}
      <fieldset data-step="vin" className="space-y-3">
        <legend className={labelCls}>VIN, держномер і пригін</legend>
        <div>
          <label htmlFor={fid('import_origin')} className={labelCls}>Звідки пригнано авто</label>
          <select id={fid('import_origin')} className={inputCls} value={origin} onChange={e => setOrigin(e.target.value as ImportOrigin | '')}>
            <option value="">Не вказано</option>
            {optionsOf(IMPORT_ORIGIN_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('vin')} className={labelCls}>VIN-код авто{origin === 'usa' ? ' *' : ''}</label>
          <input id={fid('vin')} className={inputCls + ' font-mono uppercase'} value={vin} maxLength={17} required={origin === 'usa'}
            onChange={e => setVin(e.target.value.toUpperCase())}
            aria-invalid={!!errors.vin} aria-describedby={[errors.vin ? fid('err-vin') : '', origin && origin !== 'usa' ? fid('vin-hint') : ''].filter(Boolean).join(' ') || undefined} />
          {origin && origin !== 'usa' && (
            <p id={fid('vin-hint')} className="text-xs text-muted-foreground mt-1">
              Радимо вказати VIN: покупець зможе сам перевірити історію авто.
            </p>
          )}
          {errors.vin && <p id={fid('err-vin')} role="alert" className={errCls}>{errors.vin}</p>}
          {ownDuplicateId && (
            <Link href={`/local/${ownDuplicateId}`} target="_blank" className="inline-flex min-h-11 items-center text-sm text-link underline">
              Відкрити моє оголошення №{ownDuplicateId}
            </Link>
          )}
          <label className="flex min-h-11 items-center gap-3 text-sm cursor-pointer">
            <input type="checkbox" className="h-4 w-4 rounded border-input" checked={showVin}
              onChange={e => setShowVin(e.target.checked)} />
            Показувати VIN на сайті
          </label>
        </div>
        <div>
          <label htmlFor={fid('plate_number')} className={labelCls}>Держномер</label>
          <input id={fid('plate_number')} className={inputCls + ' font-mono uppercase'} value={plate} maxLength={20}
            placeholder="AA1234BB" onChange={e => setPlate(e.target.value.toUpperCase())}
            aria-invalid={!!errors.plate_number} aria-describedby={errors.plate_number ? fid('err-plate_number') : undefined} />
          {errors.plate_number && <p id={fid('err-plate_number')} role="alert" className={errCls}>{errors.plate_number}</p>}
          <label className="flex min-h-11 items-center gap-3 text-sm cursor-pointer">
            <input type="checkbox" className="h-4 w-4 rounded border-input" checked={showPlate}
              onChange={e => setShowPlate(e.target.checked)} />
            Показувати держномер на сайті
          </label>
          <p className="text-xs text-muted-foreground">
            Без позначки номер і VIN бачите лише ви та модератори сайту.
          </p>
        </div>
        {showAuction ? (
          <div>
            <label htmlFor={fid('auction_history_url')} className={labelCls}>Посилання на лот аукціону (необов&apos;язково)</label>
            <input id={fid('auction_history_url')} className={inputCls} type="url" inputMode="url" placeholder="https://"
              value={auctionUrl} maxLength={500} onChange={e => setAuctionUrl(e.target.value)}
              aria-invalid={!!errors.auction_history_url}
              aria-describedby={[errors.auction_history_url ? fid('err-auction_history_url') : '', fid('auction-hint')].filter(Boolean).join(' ')} />
            <p id={fid('auction-hint')} className="text-xs text-muted-foreground mt-1">
              Якщо авто куплене на аукціоні (Copart, IAAI), покупець побачить фото до ремонту й пошкодження та більше
              довірятиме оголошенню. Сторінка лота може показувати повний VIN. Якщо VIN є в самій адресі, а на сайті
              його приховано, посилання бачите лише ви та модератори.
            </p>
            {errors.auction_history_url && (
              <p id={fid('err-auction_history_url')} role="alert" className={errCls}>{errors.auction_history_url}</p>
            )}
          </div>
        ) : auctionUrl && (
          <p role="status" className="text-xs text-muted-foreground">
            Посилання на лот аукціону не буде збережено: не вказано, звідки пригнано авто.
          </p>
        )}
      </fieldset>

      {stepHeading('price')}
      <div data-step="price" className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="sm:col-span-2">
          <label htmlFor={fid('price')} className={labelCls}>Ціна *</label>
          <NumberInput plain id={fid('price')} aria-invalid={!!errors.price} aria-describedby={errors.price ? fid('err-price') : undefined} className={inputCls} value={price} onValueChange={setPrice} required placeholder="500000" min={0} />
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

      <div data-step="price">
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
      {stepHeading('photos')}
      <div data-step="photos">
        <span className={labelCls}>Фото</span>
        {isEdit && createdListingId ? (
          <PhotoUploadBlock
            ref={photosRef}
            listingId={createdListingId}
            config={config}
            initial={(initial as LocalListing | undefined)?.images ?? []}
            remoderates={REMODERATED_STATUSES.includes(initial?.status ?? '')}
          />
        ) : (
          <CreateModePhotoPicker config={config} files={pendingFiles} onChange={files => { setPendingFiles(files); setPhotoError(''); }} />
        )}
        {photoError && <p role="alert" data-form-error tabIndex={-1} className="text-xs text-destructive mt-1">{photoError}</p>}
      </div>

      <div data-step="photos">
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

      {stepHeading('contact')}
      <div data-step="contact">
        <label htmlFor={fid('contact_phone')} className={labelCls}>Контактний телефон</label>
        {phoneLocked ? (
          <>
            <input id={fid('contact_phone')} className={inputCls} type="tel" readOnly value={authUser?.verified_phone ?? ''}
              aria-invalid={!!errors.contact_phone}
              aria-describedby={errors.contact_phone ? fid('err-contact_phone') : undefined} />
            {errors.contact_phone && <p id={fid('err-contact_phone')} role="alert" className={errCls}>{errors.contact_phone}</p>}
          </>
        ) : (
          <PhoneInput id={fid('contact_phone')} value={contactPhone} error={errors.contact_phone}
            onValueChange={value => { setContactPhone(value); setErrors(prev => ({ ...prev, contact_phone: '' })); }} />
        )}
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
        <div data-step="contact">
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

      {nothingChanged && (
        <p role="alert" className="text-sm text-foreground bg-warning/15 border border-warning rounded-lg p-3">
          Нічого не змінено, тому оголошення не надіслано на перевірку.
          {initial?.rejection_reason && <> Причина відхилення: {initial.rejection_reason}.</>}{' '}
          Виправте поля або фото й натисніть «Зберегти зміни» ще раз.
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
