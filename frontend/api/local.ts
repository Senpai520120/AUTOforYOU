import { apiBlob, apiFetch, apiGet, apiPost, apiPatch, apiPut, apiDelete, apiUpload } from './client';
import { firstDataMessage, getErrorMessage, ApiError } from '@/lib/errors';
import {
  ImportEstimateResponse,
  CatalogItem,
  LocalListing,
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

export interface FailedUpload {
  file: File;
  reason: string;
}
export interface PhotoUploadResult {
  created: LocalListingImage[];
  failed: FailedUpload[];
}

/**
 * One request per photo: all of them together do not fit the body limit of the proxy.
 * A photo the server refuses (400) is skipped. Any other failure stops the queue, so that a retry
 * sends the rest in the chosen order and the first of them can still become the main one.
 */
async function uploadImages(
  listingId: number, files: File[], onProgress?: (done: number) => void,
): Promise<PhotoUploadResult> {
  const result: PhotoUploadResult = { created: [], failed: [] };
  for (const [index, file] of files.entries()) {
    const fd = new FormData();
    fd.append('images', file);
    try {
      result.created.push(...await apiUpload<LocalListingImage[]>(`/api/v1/local/listings/${listingId}/images/`, fd));
    } catch (err: unknown) {
      const refused = err instanceof ApiError && err.status === 400;
      // the server names the file itself, the list of failures does it too
      const reason = (refused && firstDataMessage(err.data)?.replace(`${file.name}: `, '')) || getErrorMessage(err);
      result.failed.push({ file, reason });
      if (!refused) {
        result.failed.push(...files.slice(index + 1).map(rest => ({ file: rest, reason: 'не надіслано' })));
        break;
      }
    }
    onProgress?.(index + 1);
  }
  return result;
}

/** A public reference list that does not change while a tab is open. A failure is not kept. */
function oncePerTab<T>(load: () => Promise<T>): () => Promise<T> {
  let kept: Promise<T> | undefined;
  return () => {
    kept ??= load().catch((e: unknown) => {
      kept = undefined;
      throw e;
    });
    return kept;
  };
}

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

/** 9.22: the answer to a check and to an import of a CSV file, one item per row. */
export interface ImportRow {
  row: number;
  title: string;
  status: 'ok' | 'duplicate' | 'error';
  errors: { column: string; message: string }[];
  listing_id: number | null;
}
export interface ImportResult {
  total: number;
  ok: number;
  unknown_columns: string[];
  rows: ImportRow[];
}

/** 9.22: the dealer's own file at an address and its last updates. `url` may hold a key: show it to the owner only. */
export interface DealerFeed {
  url: string;
  submit_new: boolean;
  confirmed_at: string;
  paused: boolean;
  switched_off: boolean;
  running: boolean;
  next_run_at: string;
}
export interface FeedRun {
  id: number;
  trigger: 'daily' | 'manual';
  status: 'running' | 'done' | 'unchanged' | 'failed' | 'refused';
  started_at: string;
  finished_at: string | null;
  error: string;
  total: number;
  created: number;
  updated: number;
  hidden: number;
  submitted: number;
  waiting_photos: number;
  problems: number;
  /** `row: null` - an ad whose row is gone from the file and which could not be hidden. */
  row_errors: { row: number | null; title: string; status: 'duplicate' | 'error'; errors: ImportRow['errors'] }[];
}
export interface MyFeed {
  feed: DealerFeed | null;
  runs: FeedRun[];
}

/** 9.46: what was read from the dealer's own post, page or text; `photos` are tokens for `importedPhoto`. */
export interface ReadAd {
  answers: Partial<LocalListing>;
  missing: string[];
  contacts_removed: boolean;
  photos: string[];
}

/** 9.19: the caller's limit of active ads; `limit: null` - no limit. */
export interface DealerLimit {
  active: number;
  limit: number | null;
  is_partner: boolean;
  package: { name: string; ends_at: string } | null;
  plans: { name: string; price_uah: string; duration_days: number; max_active_listings: number }[];
}
export interface SubmitReadyResult {
  rows: { listing_id: number; title: string; status: 'ok' | 'error'; message: string }[];
  next_after: number;
  remaining: number;
}

function importForm(file: File, fields: Record<string, string> = {}): FormData {
  const form = new FormData();
  form.append('file', file);
  Object.entries(fields).forEach(([name, value]) => form.append(name, value));
  return form;
}

/** 9.14: tabs of «Мої оголошення»; the server filters and counts. */
export const MY_LISTING_SECTIONS = ['current', 'active', 'pending', 'rejected', 'draft', 'hidden', 'archive'] as const;
export type MyListingSection = (typeof MY_LISTING_SECTIONS)[number];
export type MyListingsPage = PaginatedResponse<LocalListing> & { counts?: Record<MyListingSection, number> };

export const localApi = {
  /** 9.10: those of the given ads that are still public, in catalog order. */
  byIds: (ids: number[]) =>
    apiGet<PaginatedResponse<LocalListing>>(`/api/v1/local/listings/?ids=${ids.join(',')}`),

  detail: (id: number) =>
    apiGet<LocalListing>(`/api/v1/local/listings/${id}/`),

  registerView: (id: number) =>
    apiPost<void>(`/api/v1/local/listings/${id}/view/`, {}),

  /** 9.22: a verified dealer's CSV file. A check writes nothing, an import makes drafts of the valid rows. */
  importTemplate: () => apiBlob('/api/v1/local/import/template/'),
  importCheck: (file: File) => apiUpload<ImportResult>('/api/v1/local/import/check/', importForm(file)),
  importCreate: (file: File) => apiUpload<ImportResult>(
    '/api/v1/local/import/', importForm(file, { agreed_to_rules: 'true', legal_confirmed: 'true' })),
  submitDraft: (id: number) => apiPost<LocalListing>(`/api/v1/local/listings/${id}/submit/`),

  readAd: (source: { url: string; text: string; is_own: boolean }) =>
    apiPost<ReadAd>('/api/v1/local/import/link/', source),
  importedPhoto: (token: string) =>
    apiBlob('/api/v1/local/import/link/photo/', { method: 'POST', body: JSON.stringify({ token }) }),

  myFeed: () => apiGet<MyFeed>('/api/v1/local/my-feed/'),
  /** The form lets nobody here without all three ticks. */
  saveFeed: (url: string, submitNew: boolean) => apiPut<MyFeed>('/api/v1/local/my-feed/', {
    url, submit_new: submitNew, owns_file: true, agreed_to_rules: true, legal_confirmed: true,
  }),
  deleteFeed: () => apiDelete('/api/v1/local/my-feed/'),
  runFeed: () => apiPost<MyFeed>('/api/v1/local/my-feed/run/'),

  dealerLimit: () => apiGet<DealerLimit>('/api/v1/local/my-dealer-limit/'),
  submitReady: (after: number) => apiPost<SubmitReadyResult>('/api/v1/local/drafts/submit/', { after }),

  create: (data: Record<string, unknown>) =>
    apiPost<LocalListing>('/api/v1/local/listings/', data),

  update: (id: number, data: Record<string, unknown>) =>
    apiPatch<LocalListing>(`/api/v1/local/listings/${id}/`, data),

  remove: (id: number) =>
    apiDelete(`/api/v1/local/listings/${id}/`),

  /** 4.3: free renewal/restore; returns the updated listing of the owner. */
  renew: (id: number) =>
    apiPost<LocalListing>(`/api/v1/local/listings/${id}/renew/`, {}),

  /** 4.3: buttons «Приховати» / «Показати знову». */
  setStatus: (id: number, status: 'hidden' | 'active') =>
    apiPatch<LocalListing>(`/api/v1/local/listings/${id}/`, { status }),

  /** 4.3: «Продано поза сайтом»; the survey (sold_where) is optional. */
  markSold: (id: number, soldWhere?: number | null) =>
    apiPatch<LocalListing>(`/api/v1/local/listings/${id}/`, {
      status: 'sold',
      sold_channel: 'off_site',
      ...(soldWhere ? { sold_where: soldWhere } : {}),
    }),

  soldWhereOptions: () =>
    apiGet<SoldWhereOption[]>('/api/v1/local/sold-where-options/'),

  makes: oncePerTab(() => apiGet<CatalogItem[]>('/api/v1/local/makes/')),

  models: (makeId: number) =>
    apiGet<CatalogItem[]>(`/api/v1/local/makes/${makeId}/models/`),

  regions: oncePerTab(() => apiGet<Region[]>('/api/v1/local/regions/')),

  cities: (regionId: number) =>
    apiGet<City[]>(`/api/v1/local/regions/${regionId}/cities/`),

  /** 8.2: search of a locality (autocomplete); limits come from config(). */
  searchCities: (params: { q: string; region?: number; limit?: number }, signal?: AbortSignal) => {
    const qs = new URLSearchParams({ q: params.q });
    if (params.region) qs.set('region', String(params.region));
    if (params.limit) qs.set('limit', String(params.limit));
    return apiFetch<CityOption[]>(`/api/v1/local/cities/?${qs.toString()}`, { signal });
  },

  vinPrefill: (vin: string) =>
    apiGet<VinPrefillResult>(`/api/v1/local/vin-prefill/${vin}/`),

  /** Own listing with phone — for editing (10-Q1). Someone else's — 404. */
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

  uploadImages,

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

  /** 4.5a: a guest gets the number after the captcha (captcha_token + honeypot field website). */
  getContactAsGuest: (listingId: number, captcha: { captcha_token?: string; website: string }) =>
    apiPost<{ contact_phone: string | null }>(`/api/v1/local/listings/${listingId}/contact/`, captcha),
};
