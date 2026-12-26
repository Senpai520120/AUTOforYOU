import type { ChatMessage } from '@/lib/types';

/** The line of a dialog in the list; the server says the same for a message of photos only. */
export const preview = (message: ChatMessage) => message.text.slice(0, 100) || 'Фото';

export const ROLE_LABELS = { master: 'Майстер', seller: 'Продавець', dealer: 'Дилер', user: 'Користувач', '': '' } as const;
