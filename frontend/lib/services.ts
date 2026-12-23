/** Directory of masters (task 9.63): types of /api/v1/services/ and labels shared by its pages. */
import { formatNumber } from '@/lib/format';

export type ProKind = 'private' | 'fop' | 'sto';
export type ProStatus = 'draft' | 'moderation' | 'published' | 'rejected' | 'blocked';
export type ServiceRequestStatus = 'new' | 'accepted' | 'done' | 'declined' | 'cancelled';
export type PriceCurrency = 'UAH' | 'USD' | 'EUR';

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
}

export interface ProDetail extends ProCardData {
  description: string;
  address: string;
  schedule: string;
  photos: ProPhoto[];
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

export type ProfileField = 'services' | 'city' | 'kind' | 'display_name' | 'phone';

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
}

export interface ClientServiceRequest extends ServiceRequestBase {
  master: number;
  master_name: string;
  master_is_public: boolean;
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

export const CURRENCY_LABELS: Record<PriceCurrency, string> = { UAH: 'грн', USD: '$', EUR: '€' };

export function priceFromLabel(offer: Pick<ProOffer, 'price_from' | 'currency'>): string {
  if (offer.price_from === null) return 'ціна за домовленістю';
  return `від ${formatNumber(offer.price_from)} ${CURRENCY_LABELS[offer.currency]}`;
}

export function carLabel(r: Pick<ServiceRequestBase, 'car_make' | 'car_model' | 'car_year'>): string {
  return [r.car_make, r.car_model, r.car_year].filter(Boolean).join(' ');
}
