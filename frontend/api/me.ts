import { apiFetch, apiGet, apiPost, apiPatch, apiDelete, apiUpload } from './client';
import { TrustedShop, Shipment, PaginatedResponse, User } from '@/lib/types';

export type ProfileUpdate = Pick<User, 'first_name' | 'last_name' | 'phone' | 'account_types' | 'import_regions'>;

export const meApi = {
  trustedShops: {
    list: (page = 1) =>
      apiGet<PaginatedResponse<TrustedShop>>(`/api/v1/auth/me/trusted-shops/${page > 1 ? `?page=${page}` : ''}`),
    create: (data: Omit<TrustedShop, 'id' | 'created_at' | 'updated_at'>) =>
      apiPost<TrustedShop>('/api/v1/auth/me/trusted-shops/', data),
    delete: (id: number) =>
      apiDelete(`/api/v1/auth/me/trusted-shops/${id}/`),
  },
  shipments: (page = 1) =>
    apiGet<PaginatedResponse<Shipment>>(`/api/v1/auth/me/shipments/${page > 1 ? `?page=${page}` : ''}`),
  profile: {
    update: (data: ProfileUpdate) => apiPatch<User>('/api/v1/auth/profile/', data),
  },
  /** The profile photo, already cut to a square (lib/avatar.ts). Both answer with the fresh profile. */
  avatar: {
    upload: (picture: Blob) => {
      const form = new FormData();
      form.append('image', picture, 'avatar.jpg');
      return apiUpload<User>('/api/v1/auth/profile/avatar/', form);
    },
    remove: () => apiDelete<User>('/api/v1/auth/profile/avatar/'),
  },
  /** Export of «Мої дані»: JSON is saved as a file via blob (no tokens in the URL). */
  exportData: async () => {
    const data = await apiGet<unknown>('/api/v1/auth/me/export/');
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `autoforyou-data-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  /** Request to delete the account (1.8): 202 and a date; the server revokes sessions and deletes cookies. */
  deleteAccount: (password: string) =>
    apiFetch<{ deletion_scheduled_for: string }>('/api/v1/auth/profile/', {
      method: 'DELETE', body: JSON.stringify({ password }),
    }),
  cancelDeletion: () => apiPost<User>('/api/v1/auth/profile/cancel-deletion/'),
};
