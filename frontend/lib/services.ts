/** Directory of masters (task 9.63): types of /api/v1/services/ and labels shared by its pages. */
import { formatNumber, CURRENCY_SIGNS } from '@/lib/format';
import { pluralUk } from '@/lib/plural';

export type ProKind = 'private' | 'fop' | 'sto';
export type ProStatus = 'draft' | 'moderation' | 'published' | 'rejected' | 'blocked';
export type ServiceRequestStatus = 'new' | 'accepted' | 'done' | 'declined' | 'cancelled';
export type PriceCurrency = 'UAH' | 'USD' | 'EUR';
export type ClientOutcome = 'completed' | 'no_agreement' | 'not_done';
export type VisitType = 'to_client' | 'to_master' | 'any';
export type FeedStatus = 'open' | 'chosen' | 'closed' | 'expired';
export type OfferStatus = 'active' | 'chosen' | 'not_chosen' | 'withdrawn';
export type OfferPriceType = 'from' | 'exact';

export interface ServiceCategory {
  id: number;
  name: string;
  slug: string;
  icon: string;
  pros_count: number;
}

export interface CatalogCity {
  id: number;
  name: string;
  region: number;
  region_name: string;
  categories: string[];
}

export interface ProOffer {
  category: number;
  category_name: string;
  category_slug: string;
  price_from: string | null;
  currency: PriceCurrency;
}

export interface ProPhoto {
  id: number;
  image: string;
  thumbnail: string;
  caption: string;
}

export interface WorkCard {
  id: number;
  before: string;
  before_thumbnail: string;
  after: string;
  after_thumbnail: string;
  text: string;
  price_uah: string | null;
  position: number;
}

export interface NewWorkCard {
  before: File;
  after: File;
  text: string;
  price_uah: string;
}

export const MAX_WORK_CARDS = 10;

/** Slug of the category that looks a car over before it is bought (services/migrations). */
export const INSPECTION_CATEGORY = 'diahnostyka';

export interface ProCardData {
  id: number;
  display_name: string;
  kind: ProKind | '';
  city: number | null;
  city_name: string;
  region_name: string;
  works_on_site: boolean;
  services: ProOffer[];
  is_verified: boolean;
  rating_avg: string | null;
  rating_count: number;
  /** Live accounts that keep this master in «Мої майстри». */
  saves_count: number;
  cover: string | null;
  /** Jobs confirmed by clients. */
  jobs_done_count: number;
  last_job_done_on: string | null;
  /** Whether to show «Показати телефон»: there is a number that may be shown (the number itself is not here). */
  has_phone: boolean;
  /** Whether to show «Написати»: the flag is on and the master accepts personal messages. */
  accepts_messages: boolean;
}

export interface ProDetail extends ProCardData {
  description: string;
  address: string;
  schedule: string;
  photos: ProPhoto[];
  /** Empty while the module is off. */
  works: WorkCard[];
}

export interface SaveState {
  saved: boolean;
  saves_count: number;
}

export interface SaveStatus extends SaveState {
  id: number;
  own: boolean;
}

/** A row of «Мої майстри»; `master` is null when he is no longer public. */
export interface SavedMaster {
  id: number;
  master: ProCardData | null;
}

export type ProfileField = 'services' | 'city' | 'kind' | 'display_name';

export interface MyProfile {
  id: number;
  display_name: string;
  kind: ProKind | '';
  phone: string;
  /** The number is the one confirmed in Telegram; it cannot be typed here. */
  phone_locked: boolean;
  region: number | null;
  city: number | null;
  city_name: string;
  address: string;
  description: string;
  schedule: string;
  works_on_site: boolean;
  services: ProOffer[];
  photos: ProPhoto[];
  works: WorkCard[];
  missing: ProfileField[];
  status: ProStatus;
  moderation_comment: string;
  is_verified: boolean;
}

export type MyProfilePatch = Partial<
  Pick<MyProfile, 'display_name' | 'kind' | 'phone' | 'city' | 'address' | 'description' | 'schedule' | 'works_on_site'>
  & { services: { category: number; price_from: string | null; currency: PriceCurrency }[] }
>;

export interface ProReview {
  id: number;
  author_name: string;
  category_name: string;
  quality: number;
  politeness: number;
  punctuality: number;
  score: string;
  text: string;
  reply: string;
  created_at: string;
}

export interface NewReview {
  quality: number;
  politeness: number;
  punctuality: number;
  text: string;
}

/** Same list as Report.Reason on the server. */
export const REPORT_REASONS = [
  ['spam', 'Спам або реклама'],
  ['wrong_info', 'Недостовірна інформація'],
  ['inappropriate', 'Неприпустимий контент'],
  ['fraud', 'Шахрайство'],
  ['other', 'Інше'],
] as const;

interface ServiceRequestBase {
  id: number;
  category_name: string;
  car_make: string;
  car_model: string;
  car_year: number | null;
  description: string;
  desired_date: string | null;
  status: ServiceRequestStatus;
  created_at: string;
  review: ProReview | null;
  /** The client's word on how it ended; '' until said. Never public. */
  client_outcome: ClientOutcome | '';
}

export interface ClientServiceRequest extends ServiceRequestBase {
  master: number;
  master_name: string;
  master_is_public: boolean;
  /** The server decides: a finished job, or an accepted one that fell through. */
  can_review: boolean;
}

export interface IncomingServiceRequest extends ServiceRequestBase {
  client_name: string;
  contact_phone: string;
}

export interface NewServiceRequest {
  master: number;
  category: number;
  car_make: string;
  car_model: string;
  car_year: number | null;
  description: string;
  desired_date: string | null;
  contact_phone: string;
  agreed_to_share: boolean;
  captcha_token?: string;
  website: string;
}

export const PRO_KIND_LABELS: Record<ProKind, string> = {
  private: 'Приватний майстер',
  fop: 'ФОП',
  sto: 'СТО',
};

export const REQUEST_STATUS_LABELS: Record<ServiceRequestStatus, string> = {
  new: 'Нова',
  accepted: 'Прийнята',
  done: 'Виконана',
  declined: 'Відхилена майстром',
  cancelled: 'Скасована',
};

export function priceFromLabel(offer: Pick<ProOffer, 'price_from' | 'currency'>): string {
  if (offer.price_from === null) return 'ціна за домовленістю';
  return `від ${formatNumber(offer.price_from)} ${CURRENCY_SIGNS[offer.currency]}`;
}

export function carLabel(r: Pick<ServiceRequestBase, 'car_make' | 'car_model' | 'car_year'>): string {
  return [r.car_make, r.car_model, r.car_year].filter(Boolean).join(' ');
}

// Booking calendar (task 9.74). Times are sent and shown as Kyiv time.

export type BookingStatus = 'proposed' | 'confirmed' | 'declined' | 'cancelled' | 'expired';

export interface BookingSlot {
  id: number;
  starts_at: string;
  ends_at: string;
}

export interface MasterSlot extends BookingSlot {
  booking: { id: number; status: BookingStatus; client_name: string } | null;
}

export interface MyBooking extends BookingSlot {
  status: BookingStatus;
  master: number;
  master_name: string;
}

export const BOOKING_STATUS_LABELS: Record<BookingStatus, string> = {
  proposed: 'Чекає на підтвердження',
  confirmed: 'Підтверджено',
  declined: 'Відхилено майстром',
  cancelled: 'Скасовано клієнтом',
  expired: 'Без відповіді майстра',
};

export const SLOT_DURATIONS = [[30, '30 хв'], [60, '1 година'], [120, '2 години'], [240, '4 години']] as const;

// Feed of requests to all masters (task 9.70).

export interface RequestPhoto {
  id: number;
  url: string;
  thumbnail_url: string;
}

export const MAX_REQUEST_PHOTOS = 5;

interface FeedRequestBase {
  id: number;
  /** Empty when the module is off or the viewer may no longer see them. */
  photos: RequestPhoto[];
  category_name: string;
  category_slug: string;
  city: number;
  city_name: string;
  car_make: string;
  car_model: string;
  car_year: number | null;
  description: string;
  visit: VisitType;
  budget_uah: string | null;
  status: FeedStatus;
  created_at: string;
  expires_at: string;
}

export interface MyOpenRequest extends FeedRequestBase {
  offers_count: number;
  lifetime_days: number;
  can_extend: boolean;
  is_hidden: boolean;
  service_request: number | null;
}

export interface NewOpenRequest {
  category: number;
  city: number;
  car_make: string;
  car_model: string;
  car_year: number | null;
  description: string;
  visit: VisitType;
  budget_uah: string | null;
  lifetime_days: number;
  captcha_token?: string;
  website: string;
}

export interface NewOffer {
  price_uah: string;
  price_type: OfferPriceType;
  text: string;
}

export interface OwnOffer extends NewOffer {
  id: number;
  status: OfferStatus;
  created_at: string;
}

export interface FeedItem extends FeedRequestBase {
  offers_count: number;
  my_offer: OwnOffer | null;
  /** This master has complained about the request already. */
  reported: boolean;
}

export interface MyOffer extends OwnOffer {
  request: FeedRequestBase;
}

export interface ClientOffer extends OwnOffer {
  master: ProCardData;
}

export interface FeedSettings {
  notify_open_requests: boolean;
  city: number | null;
  city_name: string;
  works_on_site: boolean;
  categories: string[];
}

export const OFFER_SORTS = [
  ['recommended', 'Рекомендовані'], ['rating', 'За рейтингом'], ['price', 'Спочатку дешевші'], ['newest', 'Спочатку нові'],
] as const;
export type OfferSort = (typeof OFFER_SORTS)[number][0];
export const LIFETIME_DAYS = [1, 2, 3] as const;

export const VISIT_LABELS: Record<VisitType, string> = {
  to_client: 'Майстер приїде до мене',
  to_master: 'Приїду сам',
  any: 'Будь-який варіант',
};

export const OUTCOME_LABELS: Record<ClientOutcome, string> = {
  completed: 'Роботу виконано',
  no_agreement: 'Не домовились',
  not_done: 'Роботу не виконано',
};

export const FEED_STATUS_LABELS: Record<FeedStatus, string> = {
  open: 'Відкрита',
  chosen: 'Майстра обрано',
  closed: 'Закрита',
  expired: 'Строк минув',
};

export const OFFER_STATUS_LABELS: Record<OfferStatus, string> = {
  active: 'Чекає на рішення',
  chosen: 'Вас обрали',
  not_chosen: 'Не обрано',
  withdrawn: 'Відкликано',
};

export const daysLabel = (days: number) => `${days} ${pluralUk(days, { one: 'день', few: 'дні', many: 'днів' })}`;

export function offerPriceLabel(offer: Pick<NewOffer, 'price_uah' | 'price_type'>): string {
  const price = `${formatNumber(offer.price_uah)} грн`;
  return offer.price_type === 'from' ? `від ${price}` : price;
}
