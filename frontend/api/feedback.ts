import { apiPost } from './client';
import type { ContactMessageCreate } from '@/lib/types';

export const feedbackApi = {
  send: (payload: ContactMessageCreate) => apiPost<void>('/api/v1/feedback/', payload),
};
