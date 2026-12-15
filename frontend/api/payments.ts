import { apiGet } from './client';
import { PaymentsConfig, PaymentStatus } from '@/lib/types';

export const paymentsApi = {
  /** Публічний. Під префіксом C2C: при вимкненому C2C відповідь 404 - викликач трактує це як enabled:false. */
  getPaymentsConfig: () => apiGet<PaymentsConfig>('/api/v1/payments/config/'),

  /** Статус власного платежу; чужий/неіснуючий - 404. */
  getPayment: (orderId: string) =>
    apiGet<PaymentStatus>(`/api/v1/payments/${encodeURIComponent(orderId)}/`),
};

export const getPaymentsConfig = paymentsApi.getPaymentsConfig;
export const getPayment = paymentsApi.getPayment;
