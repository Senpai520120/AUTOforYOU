import { apiGet } from './client';
import { PaginatedResponse, PaymentHistoryItem, PaymentsConfig, PaymentStatus } from '@/lib/types';

export const paymentsApi = {
  /** Публічний. Під префіксом C2C: при вимкненому C2C відповідь 404 - викликач трактує це як enabled:false. */
  getPaymentsConfig: () => apiGet<PaymentsConfig>('/api/v1/payments/config/'),

  /** Статус власного платежу; чужий/неіснуючий - 404. */
  getPayment: (orderId: string) =>
    apiGet<PaymentStatus>(`/api/v1/payments/${encodeURIComponent(orderId)}/`),

  /** Історія власних платежів; при вимкнених платежах - 404. */
  getMyPayments: (page = 1) =>
    apiGet<PaginatedResponse<PaymentHistoryItem>>(`/api/v1/payments/mine/?page=${page}`),
};

export const getPaymentsConfig = paymentsApi.getPaymentsConfig;
export const getPayment = paymentsApi.getPayment;
export const getMyPayments = paymentsApi.getMyPayments;
