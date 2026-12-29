import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from 'react';
import { getConversation } from '@/api/messages';
import { getErrorMessage } from '@/lib/errors';
import { useVisibleInterval } from '@/lib/useVisibleInterval';
import type { ChatMessage, ConversationBlockState, ConversationDetail, ConversationSummary, User } from '@/lib/types';
import { preview } from './conversation-text';
import { useChatScroll } from './useChatScroll';

/** The poll gives the latest portion: previously loaded messages are kept. */
function mergeLatest(prev: ChatMessage[], latest: ChatMessage[]): ChatMessage[] {
  if (!latest.length) return prev;
  const [firstId, lastId] = [latest[0].id, latest[latest.length - 1].id];
  // A message sent while the poll was on its way is newer than its answer: it stays until the next one.
  return [...prev.filter(m => m.id < firstId), ...latest, ...prev.filter(m => m.id > lastId)];
}

interface ThreadOptions {
  activeId: number | null;
  user: User | null;
  setConversations: Dispatch<SetStateAction<ConversationSummary[]>>;
  /** Clears what belongs to the screen of a dialogue; `switched` is false on a reload of the same one. Stable. */
  onOpen: (switched: boolean) => void;
  setError: (message: string) => void;
}

/** The open dialogue: loading, earlier messages, polling and the scroll to a new message. */
export function useThread({ activeId, user, setConversations, onOpen, setError }: ThreadOptions) {
  const [active, setActive] = useState<ConversationDetail | null>(null);
  const [loadingThread, setLoadingThread] = useState(false);
  const [loadingEarlier, setLoadingEarlier] = useState(false);
  const [threadError, setThreadError] = useState<unknown>(null);
  // Changes with every opened or closed dialogue: a late answer must not replace the one on the screen.
  const threadVersion = useRef(0);
  const activeIdRef = useRef<number | null>(null);
  // A poll answer requested before the block changed still carries the old state.
  const blockVersion = useRef(0);

  const loadEarlier = async () => {
    if (!active || !active.messages.length) return;
    const id = active.id;
    setLoadingEarlier(true);
    try {
      const data = await getConversation(id, active.messages[0].id);
      setActive(prev => prev && prev.id === id ? { ...prev, messages: [...data.messages, ...prev.messages], has_earlier: data.has_earlier } : prev);
    } catch (e) {
      setError(getErrorMessage(e));
    } finally {
      setLoadingEarlier(false);
    }
  };

  const openConversation = useCallback(async (id: number) => {
    const version = ++threadVersion.current;
    onOpen(id !== activeIdRef.current);
    activeIdRef.current = id;
    setLoadingThread(true);
    setActive(null);
    setThreadError(null);
    try {
      const data = await getConversation(id);
      if (version !== threadVersion.current) return;
      setActive(data);
      // mark as read locally
      setConversations(prev =>
        prev.map(c => (c.id === id ? { ...c, unread_count: 0 } : c))
      );
    } catch (e) {
      if (version === threadVersion.current) setThreadError(e);
    } finally {
      if (version === threadVersion.current) setLoadingThread(false);
    }
  }, [onOpen, setConversations]);

  useEffect(() => {
    if (activeId && user) void openConversation(activeId);
  }, [activeId, user, openConversation]);

  // poll active thread every 15s (paused on a hidden tab, immediate request when returning)
  const pollThread = useCallback(() => {
    if (!activeId) return;
    const thread = threadVersion.current;
    const version = blockVersion.current;
    getConversation(activeId).then(data => {
      if (thread !== threadVersion.current || version !== blockVersion.current) return;
      setActive(prev => (prev && prev.id === data.id
        ? { ...data, messages: mergeLatest(prev.messages, data.messages), has_earlier: prev.has_earlier }
        : data));
      setConversations(prev =>
        prev.map(c => {
          if (c.id !== activeId) return c;
          // The answer may be older than a message sent meanwhile; the list then keeps the newer one.
          if (data.last_message_at < c.last_message_at) return { ...c, unread_count: 0 };
          return { ...c, unread_count: 0, last_message_at: data.last_message_at, last_message_text: data.messages.length ? preview(data.messages[data.messages.length - 1]) : c.last_message_text };
        })
      );
    }).catch(() => {
      // Background poller: the error is not shown, the next cycle will repeat the request.
    });
  }, [activeId, setConversations]);
  useVisibleInterval(pollThread, 15000, !!activeId);

  const logRef = useChatScroll(active, user?.id);

  /** Whether this dialogue is still the one asked for: it may be switched while the server answers. */
  const isShown = (id: number) => activeIdRef.current === id;

  const appendSent = (id: number, msg: ChatMessage) => {
    setActive(prev => prev && prev.id === id ? {
      ...prev,
      messages: prev.messages.some(m => m.id === msg.id) ? prev.messages : [...prev.messages, msg],
      messages_left: prev.messages_left === null ? null : Math.max(prev.messages_left - 1, 0),
    } : prev);
  };

  /** Call before a request; the answer tells whether the dialogue was opened or closed meanwhile. */
  const watchThread = () => {
    const thread = threadVersion.current;
    return () => thread === threadVersion.current;
  };

  const applyBlock = (id: number, block: ConversationBlockState) => {
    blockVersion.current += 1;
    setActive(prev => (prev && prev.id === id ? { ...prev, block } : prev));
  };

  return {
    active, loadingThread, threadError, loadingEarlier, loadEarlier, openConversation, logRef,
    isShown, appendSent, watchThread, applyBlock,
  };
}
