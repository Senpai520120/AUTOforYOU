import { apiGet, apiPost, apiFetch } from '@/api/client';
import type { PaginatedResponse, SavedSearch, SavedSearchConfig, SavedSearchKind } from '@/lib/types';

export function getSavedSearches(page = 1) {
  return apiGet<PaginatedResponse<SavedSearch>>(`/api/v1/saved-searches/${page > 1 ? `?page=${page}` : ''}`);
}

export function getSavedSearchConfig() {
  return apiGet<SavedSearchConfig>('/api/v1/saved-searches/config/');
}

export function createSavedSearch(
  name: string, filters: Record<string, string>, notify = true, kind: SavedSearchKind = 'local',
) {
  return apiPost<SavedSearch>('/api/v1/saved-searches/', { name, kind, filters, notify });
}

export function deleteSavedSearch(id: number) {
  return apiFetch<void>(`/api/v1/saved-searches/${id}/`, { method: 'DELETE' });
}

export function patchSavedSearch(id: number, data: Partial<Pick<SavedSearch, 'name' | 'notify' | 'email' | 'frequency'>>) {
  return apiFetch<SavedSearch>(`/api/v1/saved-searches/${id}/`, {
    method: 'PATCH',
    body: JSON.stringify(data),
  });
}
