import { apiDelete, apiGet, apiPost, apiPut } from './client';
import type {
  BrokerLeadDetail, DealCostKey, BrokerLeadList, BrokerStaffRef, Lead, LeadCreate, LeadCreated, LeadEmailOptions, LeadPartnerStatus,
  LeadQuestionKey, LeadStatus, PaginatedResponse,
} from '@/lib/types';
import { API_URL } from '@/lib/config';

export const leadsApi = {
  /**
   * idempotencyKey: UUID of one form submission; a repeat with the same key does not create a second request
   * (10.13).
   */
  create: (payload: LeadCreate, idempotencyKey?: string) =>
    apiPost<LeadCreated>('/api/v1/leads/', payload, idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined),
  emailOptions: () => apiGet<LeadEmailOptions>('/api/v1/leads/email-options/'),
  sendCalculation: (payload: {
    email: string; calculation_id: number; calculation_token?: string; captcha_token?: string; website?: string;
  }) => apiPost<void>('/api/v1/leads/send-calculation/', payload),
  mine: (page = 1) => apiGet<PaginatedResponse<Lead>>(`/api/v1/leads/mine/${page > 1 ? `?page=${page}` : ''}`),
};

export const brokerLeadsApi = {
  list: (params: Record<string, string>) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
    return apiGet<BrokerLeadList>(`/api/v1/broker/leads/${qs ? `?${qs}` : ''}`);
  },
  detail: (id: number) => apiGet<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/`),
  take: (id: number) => apiPost<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/take/`),
  setStatus: (id: number, status: LeadStatus, note: string) =>
    apiPost<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/status/`, { status, note }),
  setQualification: (id: number, answers: Partial<Record<LeadQuestionKey, boolean | null>>) =>
    apiPost<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/qualification/`, answers),
  exportUrl: (status: string) => {
    const qs = status ? `?status=${encodeURIComponent(status)}` : '';
    return `${API_URL}/api/v1/broker/leads/export.csv${qs}`;
  },
  setPartnerStatus: (id: number, partner_status: LeadPartnerStatus) =>
    apiPost<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/partner-status/`, { partner_status }),
  staff: () => apiGet<BrokerStaffRef[]>('/api/v1/broker/staff/'),
  assign: (id: number, assignee: number | null) =>
    apiPost<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/assignee/`, { assignee }),
  addNote: (id: number, text: string) => apiPost<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/notes/`, { text }),
  /** Replaces the whole record: an empty line is null. */
  saveActual: (id: number, data: Partial<Record<DealCostKey, string | null>> & { comment: string }) =>
    apiPut<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/actual/`, data),
  /** remindAt is a datetime-local value without a zone: the server reads it as Kyiv time. */
  setReminder: (id: number, remindAt: string) =>
    apiPut<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/reminder/`, { remind_at: remindAt }),
  finishReminder: (id: number) => apiPost<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/reminder/done/`),
  cancelReminder: (id: number) => apiDelete<BrokerLeadDetail>(`/api/v1/broker/leads/${id}/reminder/`),
};
