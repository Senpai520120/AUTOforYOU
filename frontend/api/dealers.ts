import { ApiError, apiDelete, apiGet, apiPatch, apiPost, apiUpload } from './client';
import { DealerApplication, type MyDealerPage, type MyDealerPagePatch } from '@/lib/types';

export interface ApplyPayload {
  company_name: string;
  full_name: string;
  contact_phone: string;
  documents?: string;
  // Required: without consent the server rejects the request with 400.
  agreed_to_processing: boolean;
  // Required: 18+ confirmation, without it the server rejects the request with 400.
  confirmed_age_18: boolean;
  // Captcha (task 1.6): widget token, or form token of the honeypot + a hidden field.
  captcha_token?: string;
  website?: string;
}

export const dealersApi = {
  apply: (data: ApplyPayload) =>
    apiPost<DealerApplication>('/api/v1/dealers/apply/', data),
  /** The latest application of this account; null = never applied (the API answers 404). */
  application: async (): Promise<DealerApplication | null> => {
    try {
      return await apiGet<DealerApplication>('/api/v1/dealers/application/');
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }
  },
};

/** Path of the public dealer page (9.21). */
export function dealerPath(slug: string, page?: number): string {
  const query = page && page > 1 ? `?page=${page}` : '';
  return `/api/v1/local/dealers/${encodeURIComponent(slug)}/${query}`;
}

const MINE = '/api/v1/local/my-dealer-page/';

export const dealerPageApi = {
  phone: (slug: string) => apiGet<{ phone: string | null }>(`${dealerPath(slug)}contact/`),
  mine: () => apiGet<MyDealerPage>(MINE),
  save: (data: MyDealerPagePatch) => apiPatch<MyDealerPage>(MINE, data),
  setLogo: (file: File) => {
    const form = new FormData();
    form.append('image', file);
    return apiUpload<MyDealerPage>(`${MINE}logo/`, form);
  },
  removeLogo: () => apiDelete<MyDealerPage>(`${MINE}logo/`),
  submit: () => apiPost<MyDealerPage>(`${MINE}submit/`),
  withdraw: () => apiPost<MyDealerPage>(`${MINE}withdraw/`),
};
