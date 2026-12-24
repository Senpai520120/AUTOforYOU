import { apiFetch, apiGet, apiPost, apiPut, apiUpload } from '@/api/client';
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

/** Публічна сторінка, власнику якої пишуть: профіль майстра або сторінка продавця (9.71). */
export type DirectTarget = { master: number } | { seller: number };

/** Діалог, який уже є з власником сторінки; 404 — написати неможливо. */
export function getDirectConversation(target: DirectTarget) {
  const query = new URLSearchParams(Object.entries(target).map(([key, id]) => [key, String(id)]));
  return apiGet<{ conversation_id: number | null }>(`/api/v1/messages/direct/?${query}`);
}

export function startDirectConversation(target: DirectTarget, text: string) {
  return apiPost<StartConversationResult>('/api/v1/messages/direct/', { ...target, text });
}

export type DirectAudience = 'everyone' | 'related';

export function getMessagingSettings() {
  return apiGet<{ direct_messages: DirectAudience | null }>('/api/v1/messages/settings/');
}

export function setMessagingSettings(audience: DirectAudience) {
  return apiPut<{ direct_messages: DirectAudience }>('/api/v1/messages/settings/', { direct_messages: audience });
}

export function getUnreadCount() {
  return apiGet<{ unread_count: number }>('/api/v1/messages/unread-count/');
}
