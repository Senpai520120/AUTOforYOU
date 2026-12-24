import { apiGet, apiPost } from './client';
import { MyReport, PaginatedResponse, ReportPayload, UserReportPayload } from '@/lib/types';

export const reportsApi = {
  mine: (page: number) =>
    apiGet<PaginatedResponse<MyReport>>(`/api/v1/reports/mine/?page=${page}`),
  create: (data: ReportPayload) =>
    apiPost<{ id: number }>('/api/v1/reports/', data),
  createAboutUser: (data: UserReportPayload) =>
    apiPost<{ reason: string; comment: string }>('/api/v1/reports/users/', data),
};
