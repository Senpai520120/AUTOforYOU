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
  // Delivery across Ukraine (2.7): id from /rates/ ua_delivery_rates; without it — «уточнюється менеджером»
  ua_delivery_rate?: number;
  // Repair (9.60): id from /rates/ repair_cost_ranges or own limits in USD
  repair_rate?: number;
  repair_min_usd?: string;
  repair_max_usd?: string;
  // Hybrid engine (hybrid/phev): petrol (default) or diesel
  hybrid_engine?: string;
  // Battery capacity, kWh (2.5): only for electric; a string as in the form field (e.g. "75.5")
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
