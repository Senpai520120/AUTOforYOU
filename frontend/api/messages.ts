import { apiFetch, apiGet, apiPost, apiUpload } from '@/api/client';
import type {
  PaginatedResponse,
  ConversationSummary,
  ConversationDetail,
  ChatMessage,
  ConversationBlockState,
  StartConversationResult,
} from '@/lib/types';

/** Список діалогів посторінково (4.7). */
export function getConversations(page = 1) {
  return apiGet<PaginatedResponse<ConversationSummary>>(`/api/v1/messages/conversations/?page=${page}`);
}

/** Останні MESSAGES_PAGE_SIZE повідомлень; `before` — id, раніше якого підвантажити порцію. */
export function getConversation(id: number, before?: number) {
  const q = before ? `?before=${before}` : '';
  return apiGet<ConversationDetail>(`/api/v1/messages/conversations/${id}/${q}`);
}

/** Text alone goes as JSON; with photos (9.14) the text may be empty. */
export function sendMessage(conversationId: number, text: string, photos: File[] = []) {
  const path = `/api/v1/messages/conversations/${conversationId}/`;
  if (!photos.length) return apiPost<ChatMessage>(path, { text });
  const form = new FormData();
  form.append('text', text);
  photos.forEach(photo => form.append('images', photo));
  return apiUpload<ChatMessage>(path, form);
}

export function setConversationBlock(conversationId: number, blocked: boolean) {
  return apiFetch<ConversationBlockState>(`/api/v1/messages/conversations/${conversationId}/block/`, {
    method: blocked ? 'POST' : 'DELETE',
  });
}

export function startConversation(
  listingType: 'local' | 'imported',
  listingId: number,
  text: string,
) {
  return apiPost<StartConversationResult>('/api/v1/messages/start/', {
    listing_type: listingType,
    listing_id: listingId,
    text,
  });
}

export function getUnreadCount() {
  return apiGet<{ unread_count: number }>('/api/v1/messages/unread-count/');
}
