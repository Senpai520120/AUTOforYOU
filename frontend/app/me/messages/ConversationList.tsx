import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import Avatar from '@/components/ui/Avatar';
import { timeAgo } from '@/lib/format';
import type { useConversations } from './useConversations';
import { ROLE_LABELS } from './conversation-text';

interface Props {
  list: ReturnType<typeof useConversations>;
  activeId: number | null;
  onSelect: (id: number) => void;
}

export default function ConversationList({ list, activeId, onSelect }: Props) {
  const { conversations, loadingConvs, convError, loadConversations, hasMoreConvs, loadingMore, loadMoreConversations } = list;
  return (
    <aside className={`${activeId ? 'hidden md:flex' : 'flex'} w-full md:w-72 border-r border-border flex-col flex-shrink-0`}>
      <div className="px-4 py-3 border-b border-border text-sm font-medium text-foreground">
        Діалоги
      </div>
      {loadingConvs ? (
        <LoadingState size="md" />
      ) : convError ? (
        <div className="p-3"><ErrorState error={convError} onRetry={loadConversations} /></div>
      ) : conversations.length === 0 ? (
        <div className="flex-1 flex items-center justify-center px-4">
          <EmptyState title="Немає діалогів." hint="Напишіть продавцю з картки оголошення або майстру з його сторінки."
            action={{ label: 'Відкрити оголошення', href: '/ua' }} />
        </div>
      ) : (
        <ul className="flex-1 overflow-y-auto divide-y divide-border">
          {conversations.map(conv => (
            <li key={conv.id}>
              <button
                onClick={() => onSelect(conv.id)}
                className={`flex w-full gap-3 text-left px-4 py-3 hover:bg-link/10 transition-colors ${activeId === conv.id ? 'bg-link/10 border-l-2 border-primary' : ''}`}
              >
                <Avatar name={conv.other_participant?.display_name || 'Менеджер'} url={conv.other_participant?.avatar_url} size={40} />
                <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-1">
                  <span className="font-medium text-foreground text-sm truncate">
                    {conv.other_participant?.display_name || 'Менеджер'}
                  </span>
                  {conv.unread_count > 0 && (
                    <span className="bg-primary text-primary-foreground text-xs font-medium rounded-full px-1.5 py-0.5 min-w-[20px] text-center">
                      <span className="sr-only">непрочитаних: </span><span>{conv.unread_count}</span>
                    </span>
                  )}
                </div>
                <div className="text-xs text-link truncate mt-0.5">
                  {conv.kind === 'direct'
                    ? [conv.other_participant && ROLE_LABELS[conv.other_participant.role ?? ''], conv.subject_title]
                      .filter(Boolean).join(' · ')
                    : `Про оголошення: ${conv.subject_title}`}
                </div>
                <div className="text-xs text-muted-foreground truncate mt-0.5">{conv.last_message_text}</div>
                <div className="text-xs text-muted-foreground mt-0.5">{timeAgo(conv.last_message_at)}</div>
                </div>
              </button>
            </li>
          ))}
          {hasMoreConvs && (
            <li className="p-3 text-center">
              <button type="button" onClick={loadMoreConversations} disabled={loadingMore}
                className="text-sm text-link hover:underline disabled:opacity-50">
                {loadingMore ? 'Завантаження…' : 'Показати ще'}
              </button>
            </li>
          )}
        </ul>
      )}
    </aside>
  );
}
