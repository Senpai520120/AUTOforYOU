import { apiGet } from './client';
import { PaginatedResponse, PaymentHistoryItem, PaymentReceipt, PaymentsConfig, PaymentStatus } from '@/lib/types';

export const paymentsApi = {
  /**
   * Public. Under the C2C prefix: when C2C is disabled the response is 404 — the caller treats it as
   * enabled:false.
   */
  getPaymentsConfig: () => apiGet<PaymentsConfig>('/api/v1/payments/config/'),

  /** Status of an own payment; someone else's or a nonexistent one — 404. */
  getPayment: (orderId: string) =>
    apiGet<PaymentStatus>(`/api/v1/payments/${encodeURIComponent(orderId)}/`),

  /** 9.14: confirmation of an own paid payment; otherwise 404. */
  getPaymentReceipt: (orderId: string) =>
    apiGet<PaymentReceipt>(`/api/v1/payments/${encodeURIComponent(orderId)}/receipt/`),

  /** History of own payments; when payments are disabled — 404. */
  getMyPayments: (page = 1) =>
    apiGet<PaginatedResponse<PaymentHistoryItem>>(`/api/v1/payments/mine/?page=${page}`),
};

export const getPaymentsConfig = paymentsApi.getPaymentsConfig;
export const getPayment = paymentsApi.getPayment;
export const getPaymentReceipt = paymentsApi.getPaymentReceipt;
export const getMyPayments = paymentsApi.getMyPayments;
