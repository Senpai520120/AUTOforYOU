import { apiGet, apiPost } from './client';
import { Deal, DealUser, PaginatedResponse, ReviewPayload } from '@/lib/types';

export const dealsApi = {
  // `page` is always sent: without it the API answers with the whole plain array
  list: (page = 1) =>
    apiGet<PaginatedResponse<Deal>>(`/api/v1/deals/?page=${page}`),

  propose: (listingId: number, buyerId: number) =>
    apiPost<Deal>('/api/v1/deals/', { listing_id: listingId, buyer_id: buyerId }),

  confirm: (dealId: number) =>
    apiPost<Deal>(`/api/v1/deals/${dealId}/confirm/`, {}),

  cancel: (dealId: number) =>
    apiPost<Deal>(`/api/v1/deals/${dealId}/cancel/`, {}),

  review: (dealId: number, data: ReviewPayload) =>
    apiPost<{ id: number; rating: number; text: string }>(`/api/v1/deals/${dealId}/review/`, data),

  listingBuyers: (listingId: number) =>
    apiGet<DealUser[]>(
      `/api/v1/deals/listing-buyers/${listingId}/`
    ),
};
