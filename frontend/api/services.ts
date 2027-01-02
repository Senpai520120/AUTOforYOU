import { apiDelete, apiFetch, apiGet, apiPatch, apiPost, apiUpload } from './client';
import type { CityOption, PaginatedResponse } from '@/lib/types';
import type {
  BookingSlot, MasterSlot, MyBooking, ClientOffer, ClientOutcome, ClientServiceRequest, FeedItem, FeedSettings, IncomingServiceRequest, MyOffer,
  MyOpenRequest, MyProfile, MyProfilePatch, NewOffer, NewOpenRequest, NewReview, NewServiceRequest, ProPhoto,
  NewWorkCard, ProReview, RequestPhoto, SavedMaster, SaveState, SaveStatus, ServiceCategory, ServiceRequestStatus, WorkCard, OfferSort,
} from '@/lib/services';

const BASE = '/api/v1/services';

export const servicesApi = {
  categories: () => apiGet<ServiceCategory[]>(`${BASE}/categories/`),
  regions: () => apiGet<{ id: number; name: string }[]>(`${BASE}/regions/`),
  cities: (region: number, q = '') =>
    apiGet<{ id: number; name: string; district_name: string }[]>(
      `${BASE}/regions/${region}/cities/${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  /** The same autocomplete of localities as in the catalog, under a prefix the C2C flag does not close. */
  searchCities: (params: { q: string; limit?: number }, signal?: AbortSignal) => {
    const qs = new URLSearchParams({ q: params.q });
    if (params.limit) qs.set('limit', String(params.limit));
    return apiFetch<CityOption[]>(`${BASE}/places/?${qs.toString()}`, { signal });
  },
  phone: (pro: number) => apiGet<{ phone: string | null }>(`${BASE}/pros/${pro}/contact/`),

  save: (pro: number) => apiPost<SaveState>(`${BASE}/pros/${pro}/save/`),
  unsave: (pro: number) => apiDelete<SaveState>(`${BASE}/pros/${pro}/save/`),
  saveStatus: (ids: string) => apiGet<SaveStatus[]>(`${BASE}/saved/status/?ids=${ids}`),
  saved: (page = 1) => apiGet<PaginatedResponse<SavedMaster>>(`${BASE}/saved/?page=${page}`),
  removeSaved: (id: number) => apiDelete(`${BASE}/saved/${id}/`),

  myProfile: () => apiGet<MyProfile>(`${BASE}/me/profile/`),
  saveProfile: (data: MyProfilePatch) => apiPatch<MyProfile>(`${BASE}/me/profile/`, data),
  submitProfile: () => apiPost<MyProfile>(`${BASE}/me/profile/submit/`),
  addPhoto: (file: File, caption: string) => {
    const form = new FormData();
    form.append('image', file);
    form.append('caption', caption);
    return apiUpload<ProPhoto>(`${BASE}/me/profile/photos/`, form);
  },
  deletePhoto: (id: number) => apiDelete(`${BASE}/me/profile/photos/${id}/`),

  addWork: (work: NewWorkCard) => {
    const form = new FormData();
    Object.entries(work).forEach(([name, value]) => form.append(name, value));
    return apiUpload<WorkCard>(`${BASE}/me/profile/works/`, form);
  },
  moveWork: (id: number, position: number) => apiPatch<WorkCard>(`${BASE}/me/profile/works/${id}/`, { position }),
  deleteWork: (id: number) => apiDelete(`${BASE}/me/profile/works/${id}/`),

  bookingSlots: () => apiGet<MasterSlot[]>(`${BASE}/booking/slots/`),
  addSlot: (starts_at: string, duration_minutes: number) =>
    apiPost<MasterSlot>(`${BASE}/booking/slots/`, { starts_at, duration_minutes }),
  deleteSlot: (id: number) => apiDelete(`${BASE}/booking/slots/${id}/`),
  freeSlots: (pro: number) => apiGet<BookingSlot[]>(`${BASE}/booking/masters/${pro}/slots/`),
  bookSlot: (slot: number) => apiPost<MyBooking>(`${BASE}/booking/slots/${slot}/book/`),
  myBookings: (page = 1) => apiGet<PaginatedResponse<MyBooking>>(`${BASE}/booking/mine/?page=${page}`),
  confirmBooking: (id: number) => apiPost<void>(`${BASE}/booking/${id}/confirm/`),
  declineBooking: (id: number) => apiPost<void>(`${BASE}/booking/${id}/decline/`),
  cancelBooking: (id: number) => apiPost<MyBooking>(`${BASE}/booking/${id}/cancel/`),

  createRequest: (data: NewServiceRequest) => apiPost<{ id: number }>(`${BASE}/requests/`, data),
  myRequests: (page = 1) => apiGet<PaginatedResponse<ClientServiceRequest>>(`${BASE}/requests/?page=${page}`),
  cancelRequest: (id: number) => apiPost<ClientServiceRequest>(`${BASE}/requests/${id}/cancel/`),
  incomingRequests: (page = 1) =>
    apiGet<PaginatedResponse<IncomingServiceRequest>>(`${BASE}/requests/incoming/?page=${page}`),
  setRequestStatus: (id: number, status: ServiceRequestStatus) =>
    apiPost<IncomingServiceRequest>(`${BASE}/requests/${id}/status/`, { status }),

  reportOutcome: (id: number, outcome: ClientOutcome) =>
    apiPost<ClientServiceRequest>(`${BASE}/requests/${id}/outcome/`, { outcome }),

  createOpenRequest: (data: NewOpenRequest) => apiPost<MyOpenRequest>(`${BASE}/open-requests/`, data),
  myOpenRequests: (page = 1) => apiGet<PaginatedResponse<MyOpenRequest>>(`${BASE}/open-requests/?page=${page}`),
  extendOpenRequest: (id: number, days: number) =>
    apiPost<MyOpenRequest>(`${BASE}/open-requests/${id}/extend/`, { days }),
  closeOpenRequest: (id: number) => apiPost<MyOpenRequest>(`${BASE}/open-requests/${id}/close/`),
  addRequestPhoto: (request: number, file: File) => {
    const form = new FormData();
    form.append('image', file);
    return apiUpload<RequestPhoto>(`${BASE}/open-requests/${request}/photos/`, form);
  },
  deleteRequestPhoto: (id: number) => apiDelete(`${BASE}/open-requests/photos/${id}/`),
  openRequestOffers: (id: number, sort: OfferSort, page = 1) =>
    apiGet<PaginatedResponse<ClientOffer>>(`${BASE}/open-requests/${id}/offers/?sort=${sort}&page=${page}`),
  chooseOffer: (id: number, offer: number, contact_phone: string) =>
    apiPost<{ service_request: number }>(`${BASE}/open-requests/${id}/offers/${offer}/choose/`,
      { contact_phone, agreed_to_share: true }),

  feed: (city: number | null, page = 1) =>
    apiGet<PaginatedResponse<FeedItem>>(`${BASE}/feed/?page=${page}${city ? `&city=${city}` : ''}`),
  feedSettings: () => apiGet<FeedSettings>(`${BASE}/feed/settings/`),
  feedUnseen: () => apiGet<{ count: number }>(`${BASE}/feed/unseen/`),
  setFeedNotify: (notify_open_requests: boolean) =>
    apiPatch<FeedSettings>(`${BASE}/feed/settings/`, { notify_open_requests }),
  reportOpenRequest: (request: number, reason: string) =>
    apiPost<void>(`${BASE}/feed/${request}/report/`, { reason }),
  createOffer: (request: number, data: NewOffer) => apiPost<MyOffer>(`${BASE}/feed/${request}/offers/`, data),
  myOffers: (page = 1) => apiGet<PaginatedResponse<MyOffer>>(`${BASE}/offers/?page=${page}`),
  withdrawOffer: (id: number) => apiPost<MyOffer>(`${BASE}/offers/${id}/withdraw/`),

  reviews: (pro: number, page = 1) => apiGet<PaginatedResponse<ProReview>>(`${BASE}/pros/${pro}/reviews/?page=${page}`),
  createReview: (request: number, data: NewReview) => apiPost<ProReview>(`${BASE}/requests/${request}/review/`, data),
  replyToReview: (review: number, reply: string) => apiPost<ProReview>(`${BASE}/reviews/${review}/reply/`, { reply }),
  reportReview: (review: number, reason: string) => apiPost<void>(`${BASE}/reviews/${review}/report/`, { reason }),
};
