import { apiFetch, apiGet, apiPost, apiPatch, apiDelete, apiUpload } from './client';
import {
  ImportEstimateResponse,
  CatalogItem,
  LocalListing,
  LocalListingFilters,
  LocalListingImage,
  LocalConfig,
  PromotionTariff,
  PromoteCheckout,
  SoldWhereOption,
  PaginatedResponse,
  Region,
  City,
  CityOption,
  VinPrefillResult,
} from '@/lib/types';

/** 9.13: null - nothing was counted on that day (the ad or the counters did not exist yet). */
export type StatsMetric = 'views' | 'phone_reveals' | 'favorites_added' | 'dialogs';
export type StatsDay = { date: string } & Record<StatsMetric, number | null>;
export interface StatsPeriod {
  days: number;
  current: Record<StatsMetric, number>;
  previous: Record<StatsMetric, number> | null;
}
export interface ListingStats {
  id: number;
  title: string;
  today: string;
  data_since: string;
  days: StatsDay[];
  periods: StatsPeriod[];
  tips: { code: string; text: string }[];
}

function buildQuery(filters: LocalListingFilters): string {
  const p = new URLSearchParams();
  Object.entries(filters).forEach(([k, v]) => {
    if (v !== undefined && v !== '' && v !== null) p.set(k, String(v));
  });
  const s = p.toString();
  return s ? `?${s}` : '';
}

/** 9.14: tabs of «Мої оголошення»; the server filters and counts. */
export const MY_LISTING_SECTIONS = ['current', 'active', 'pending', 'rejected', 'draft', 'hidden', 'archive'] as const;
export type MyListingSection = (typeof MY_LISTING_SECTIONS)[number];
export type MyListingsPage = PaginatedResponse<LocalListing> & { counts?: Record<MyListingSection, number> };

export const localApi = {
  list: (filters: LocalListingFilters = {}) =>
    apiGet<PaginatedResponse<LocalListing>>(`/api/v1/local/listings/${buildQuery(filters)}`),

  /** 9.10: those of the given ads that are still public, in catalog order. */
  byIds: (ids: number[]) =>
    apiGet<PaginatedResponse<LocalListing>>(`/api/v1/local/listings/?ids=${ids.join(',')}`),

  detail: (id: number) =>
    apiGet<LocalListing>(`/api/v1/local/listings/${id}/`),

  registerView: (id: number) =>
    apiPost<void>(`/api/v1/local/listings/${id}/view/`, {}),

  create: (data: Record<string, unknown>) =>
    apiPost<LocalListing>('/api/v1/local/listings/', data),

  update: (id: number, data: Record<string, unknown>) =>
    apiPatch<LocalListing>(`/api/v1/local/listings/${id}/`, data),

  remove: (id: number) =>
    apiDelete(`/api/v1/local/listings/${id}/`),

  /** 4.3: безкоштовне продовження/відновлення; повертає оновлене оголошення власника. */
  renew: (id: number) =>
    apiPost<LocalListing>(`/api/v1/local/listings/${id}/renew/`, {}),

  /** 4.3: «Приховати» / «Показати знову». */
  setStatus: (id: number, status: 'hidden' | 'active') =>
    apiPatch<LocalListing>(`/api/v1/local/listings/${id}/`, { status }),

  /** 4.3: «Продано поза сайтом»; опитування (sold_where) необов'язкове. */
  markSold: (id: number, soldWhere?: number | null) =>
    apiPatch<LocalListing>(`/api/v1/local/listings/${id}/`, {
      status: 'sold',
      sold_channel: 'off_site',
      ...(soldWhere ? { sold_where: soldWhere } : {}),
    }),

  soldWhereOptions: () =>
    apiGet<SoldWhereOption[]>('/api/v1/local/sold-where-options/'),

  makes: () =>
    apiGet<CatalogItem[]>('/api/v1/local/makes/'),

  models: (makeId: number) =>
    apiGet<CatalogItem[]>(`/api/v1/local/makes/${makeId}/models/`),

  regions: () =>
    apiGet<Region[]>('/api/v1/local/regions/'),

  cities: (regionId: number) =>
    apiGet<City[]>(`/api/v1/local/regions/${regionId}/cities/`),

  /** 8.2: пошук населеного пункту (автодоповнення); ліміти — з config(). */
  searchCities: (params: { q: string; region?: number; limit?: number }, signal?: AbortSignal) => {
    const qs = new URLSearchParams({ q: params.q });
    if (params.region) qs.set('region', String(params.region));
    if (params.limit) qs.set('limit', String(params.limit));
    return apiFetch<CityOption[]>(`/api/v1/local/cities/?${qs.toString()}`, { signal });
  },

  vinPrefill: (vin: string) =>
    apiGet<VinPrefillResult>(`/api/v1/local/vin-prefill/${vin}/`),

  /** Своє оголошення з телефоном - для редагування (10-Q1). Чуже - 404. */
  ownerDetail: (id: number) =>
    apiGet<LocalListing>(`/api/v1/local/my-listings/${id}/`),

  config: () =>
    apiGet<LocalConfig>('/api/v1/local/config/'),

  /** 9.12: the cabinet list without the archive; the server filters both. */
  myListingStats: (id: number) =>
    apiGet<ListingStats>(`/api/v1/local/my-listings/${id}/stats/`),

  myListings: (section: MyListingSection, page = 1) =>
    apiGet<MyListingsPage>(
      `/api/v1/local/my-listings/?section=${section}${page > 1 ? `&page=${page}` : ''}`,
    ),

  uploadImages: (listingId: number, files: File[]) => {
    const fd = new FormData();
    files.forEach(f => fd.append('images', f));
    return apiUpload<LocalListingImage[]>(`/api/v1/local/listings/${listingId}/images/`, fd);
  },

  /** keepalive: the request outlives the page (deletion confirmed by leaving it). */
  deleteImage: (listingId: number, imgId: number, keepalive = false) =>
    apiFetch<void>(`/api/v1/local/listings/${listingId}/images/${imgId}/`, { method: 'DELETE', keepalive }),

  setPrimaryImage: (listingId: number, imgId: number) =>
    apiFetch<LocalListingImage>(`/api/v1/local/listings/${listingId}/images/${imgId}/`, { method: 'PATCH' }),

  /** ids: every photo of the ad in the new order; the first one becomes the main photo. */
  reorderImages: (listingId: number, ids: number[]) =>
    apiFetch<LocalListingImage[]>(`/api/v1/local/listings/${listingId}/images/order/`, {
      method: 'PUT', body: JSON.stringify({ ids }),
    }),

  /** Turns the photo 90° clockwise; the server answers with new file URLs. */
  rotateImage: (listingId: number, imgId: number) =>
    apiFetch<LocalListingImage>(`/api/v1/local/listings/${listingId}/images/${imgId}/rotate/`, { method: 'POST' }),

  tariffs: () =>
    apiGet<PromotionTariff[]>('/api/v1/local/tariffs/'),

  promote: (listingId: number, tariffCode: string) =>
    apiPost<PromoteCheckout>(`/api/v1/local/listings/${listingId}/promote/`, { tariff: tariffCode }),

  importEstimate: (listingId: number) =>
    apiGet<ImportEstimateResponse>(`/api/v1/local/listings/${listingId}/import-estimate/`),

  getContact: (listingId: number) =>
    apiGet<{ contact_phone: string | null }>(`/api/v1/local/listings/${listingId}/contact/`),

  /** 4.5a: гість отримує номер після капчі (captcha_token + honeypot-поле website). */
  getContactAsGuest: (listingId: number, captcha: { captcha_token?: string; website: string }) =>
    apiPost<{ contact_phone: string | null }>(`/api/v1/local/listings/${listingId}/contact/`, captcha),
};
