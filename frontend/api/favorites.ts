import { apiGet, apiPost, apiFetch } from '@/api/client';
import type { FavoriteItem, PaginatedResponse } from '@/lib/types';

type ListingType = 'local' | 'imported';

export function getFavorites(page = 1) {
  return apiGet<PaginatedResponse<FavoriteItem>>(`/api/v1/favorites/${page > 1 ? `?page=${page}` : ''}`);
}

export function addFavorite(listingType: ListingType, listingId: number) {
  return apiPost<FavoriteItem>('/api/v1/favorites/', { listing_type: listingType, listing_id: listingId });
}

/** DELETE has no body (10-Q17): the target goes in the query string. */
export function removeFavorite(listingType: ListingType, listingId: number) {
  const q = new URLSearchParams({ listing_type: listingType, listing_id: String(listingId) });
  return apiFetch<{ deleted: boolean }>(`/api/v1/favorites/?${q.toString()}`, { method: 'DELETE' });
}

export function getFavoriteStatus(listingType: ListingType, listingId: number) {
  const q = new URLSearchParams({ listing_type: listingType, listing_id: String(listingId) });
  return apiGet<{ is_favorite: boolean }>(`/api/v1/favorites/status/?${q.toString()}`);
}
