import { apiDelete, apiGet, apiPatch, apiPost, apiUpload } from './client';
import type { PaginatedResponse } from '@/lib/types';
import type {
  ClientServiceRequest, IncomingServiceRequest, MyProfile, MyProfilePatch, NewReview, NewServiceRequest, ProPhoto,
  ProReview,
  SavedMaster, SaveState, SaveStatus, ServiceCategory, ServiceRequestStatus,
} from '@/lib/services';

const BASE = '/api/v1/services';

export const servicesApi = {
  categories: () => apiGet<ServiceCategory[]>(`${BASE}/categories/`),
  regions: () => apiGet<{ id: number; name: string }[]>(`${BASE}/regions/`),
  cities: (region: number, q = '') =>
    apiGet<{ id: number; name: string; district_name: string }[]>(
      `${BASE}/regions/${region}/cities/${q ? `?q=${encodeURIComponent(q)}` : ''}`),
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

  createRequest: (data: NewServiceRequest) => apiPost<{ id: number }>(`${BASE}/requests/`, data),
  myRequests: (page = 1) => apiGet<PaginatedResponse<ClientServiceRequest>>(`${BASE}/requests/?page=${page}`),
  cancelRequest: (id: number) => apiPost<ClientServiceRequest>(`${BASE}/requests/${id}/cancel/`),
  incomingRequests: (page = 1) =>
    apiGet<PaginatedResponse<IncomingServiceRequest>>(`${BASE}/requests/incoming/?page=${page}`),
  setRequestStatus: (id: number, status: ServiceRequestStatus) =>
    apiPost<IncomingServiceRequest>(`${BASE}/requests/${id}/status/`, { status }),

  reviews: (pro: number, page = 1) => apiGet<PaginatedResponse<ProReview>>(`${BASE}/pros/${pro}/reviews/?page=${page}`),
  createReview: (request: number, data: NewReview) => apiPost<ProReview>(`${BASE}/requests/${request}/review/`, data),
  replyToReview: (review: number, reply: string) => apiPost<ProReview>(`${BASE}/reviews/${review}/reply/`, { reply }),
  reportReview: (review: number, reason: string) => apiPost<void>(`${BASE}/reviews/${review}/report/`, { reason }),
};
