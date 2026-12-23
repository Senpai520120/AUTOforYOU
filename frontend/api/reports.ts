import { apiPost } from './client';
import { ReportPayload, UserReportPayload } from '@/lib/types';

export const reportsApi = {
  create: (data: ReportPayload) =>
    apiPost<{ id: number }>('/api/v1/reports/', data),
  createAboutUser: (data: UserReportPayload) =>
    apiPost<{ id: number }>('/api/v1/reports/users/', data),
};
