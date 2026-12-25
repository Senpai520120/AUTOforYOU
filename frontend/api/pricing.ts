import { apiFetch, apiPost, apiGet } from './client';
import { CalcRatesResponse, CalcResult, Calculation, PaginatedResponse, SharedCalculation } from '@/lib/types';

export interface CalcInputs {
  auction_price_usd: string;
  engine_cc: number;
  fuel_type: string;
  vehicle_year: number;
  auction: string;
  auction_location: string;
  // State of the auction yard (2.20): the API takes the region from it
  us_state?: string;
  us_port: string;
  eu_port: string;
  member_type?: string;
  payment_type?: string;
  title_type?: string;
  // Доставка по Україні (2.7): id з /rates/ ua_delivery_rates; без нього — «уточнюється менеджером»
  ua_delivery_rate?: number;
  // Ремонт (9.60): id з /rates/ repair_cost_ranges або власні межі в USD
  repair_rate?: number;
  repair_min_usd?: string;
  repair_max_usd?: string;
  // Двигун гібрида (hybrid/phev): petrol (типово) або diesel
  hybrid_engine?: string;
  // Ємність батареї, кВт·год (2.5): лише для electric, рядок як у полі форми (напр. "75.5")
  battery_capacity_kwh?: string;
}

/** Form options; the calculator layout preloads the same address. */
export const CALC_OPTIONS_PATH = '/api/v1/pricing/rates/';

export const pricingApi = {
  options: () => apiGet<CalcRatesResponse>(CALC_OPTIONS_PATH),

  calculate: (inputs: CalcInputs) =>
    apiPost<CalcResult>('/api/v1/pricing/calculate/', inputs),

  share: (id: number, calculationToken?: string) =>
    apiPost<{ share_token: string; expires_on: string | null }>(`/api/v1/pricing/calculations/${id}/share/`, { calculation_token: calculationToken }),

  revokeShare: (id: number, calculationToken?: string) =>
    apiFetch<void>(`/api/v1/pricing/calculations/${id}/share/`, {
      method: 'DELETE', body: JSON.stringify({ calculation_token: calculationToken }),
    }),

  // POST keeps the token out of addresses and server logs.
  shared: (shareToken: string) =>
    apiPost<SharedCalculation>('/api/v1/pricing/shared/', { share_token: shareToken }),

  myCalculations: (page = 1) =>
    apiGet<PaginatedResponse<Calculation>>(`/api/v1/auth/me/calculations/${page > 1 ? `?page=${page}` : ''}`),
};
