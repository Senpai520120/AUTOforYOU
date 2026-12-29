import { useCallback, useEffect, useState } from 'react';
import { getConversations } from '@/api/messages';
import { getErrorMessage } from '@/lib/errors';
import { useVisibleInterval } from '@/lib/useVisibleInterval';
import type { ConversationSummary, User } from '@/lib/types';

const LIST_POLL_MS = 30_000;

/** The list of dialogues, page by page. */
export function useConversations(user: User | null, setError: (message: string) => void) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [convPage, setConvPage] = useState(1);
  const [hasMoreConvs, setHasMoreConvs] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadingConvs, setLoadingConvs] = useState(true);
  const [convError, setConvError] = useState<unknown>(null);

  const loadConversations = useCallback(async () => {
    setLoadingConvs(true);
    setConvError(null);
    try {
      const data = await getConversations(1);
      setConversations(data.results);
      setConvPage(1);
      setHasMoreConvs(Boolean(data.next));
    } catch (e) {
      setConvError(e);
    } finally {
      setLoadingConvs(false);
    }
  }, []);

  useEffect(() => {
    if (user) void loadConversations();
  }, [user, loadConversations]);

  // A new dialogue and unread marks appear without a reload; pages loaded earlier stay below.
  const pollConversations = useCallback(() => {
    getConversations(1).then(({ results }) => {
      setConversations(prev => [...results, ...prev.filter(c => !results.some(r => r.id === c.id))]);
    }).catch(() => { /* a background request: the next one repeats it */ });
  }, []);
  useVisibleInterval(pollConversations, LIST_POLL_MS, Boolean(user) && !loadingConvs && !convError);

  const loadMoreConversations = async () => {
    setLoadingMore(true);
    try {
      const data = await getConversations(convPage + 1);
      setConversations(prev => [...prev, ...data.results.filter(c => !prev.some(p => p.id === c.id))]);
      setConvPage(convPage + 1);
      setHasMoreConvs(Boolean(data.next));
    } catch (e) {
      setError(getErrorMessage(e));
    } finally {
      setLoadingMore(false);
    }
  };

  return { conversations, setConversations, loadingConvs, convError, loadConversations, hasMoreConvs, loadingMore, loadMoreConversations };
}
