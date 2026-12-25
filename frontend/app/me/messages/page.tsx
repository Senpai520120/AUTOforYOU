'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useRequireAuth } from '@/lib/use-require-auth';
import { useRouter, useSearchParams } from 'next/navigation';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import { ApiError } from '@/lib/errors';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import ConversationList from './ConversationList';
import ThreadView from './ThreadView';
import { preview } from './conversation-text';
import { useBlockUser } from './useBlockUser';
import { useComposer } from './useComposer';
import { useConversations } from './useConversations';
import { useThread } from './useThread';

export default function MessagesPage() {
  const { user, loading } = useRequireAuth();
  const searchParams = useSearchParams();
  const router = useRouter();

  // The open dialogue lives in the URL, so «Back» closes it.
  const activeId = Number(searchParams.get('conv')) || null;
  const [error, setError] = useState('');
  const [confirmBlock, setConfirmBlock] = useState(false);

  const list = useConversations(user, setError);
  const composer = useComposer(setError);
  const { reset: resetComposer } = composer;
  const resetForOpen = useCallback((switched: boolean) => {
    resetComposer(switched);
    setError('');
    setConfirmBlock(false);
  }, [resetComposer]);
  const thread = useThread({ activeId, user, setConversations: list.setConversations, onOpen: resetForOpen, setError });
  const { active, loadingThread, threadError, openConversation } = thread;
  const block = useBlockUser({ active, watchThread: thread.watchThread, applyBlock: thread.applyBlock, setConfirmBlock, setError });

  const handleSend = () => composer.send(activeId, {
    isShown: thread.isShown,
    onSent: (id, msg) => {
      thread.appendSent(id, msg);
      list.setConversations(prev =>
        prev.map(c =>
          c.id === id ? { ...c, last_message_text: preview(msg), last_message_at: msg.created_at } : c
        )
      );
    },
  });

  // Native history calls keep useSearchParams in step without a server round trip. A dialogue opened from
  // the list is one new entry (marked, so «Назад» can return through it); switching dialogues replaces it.
  const selectConversation = (id: number) => {
    const url = `/me/messages?conv=${id}`;
    if (id === activeId) void openConversation(id);
    else if (activeId) window.history.replaceState({ listBehind: window.history.state?.listBehind }, '', url);
    else window.history.pushState({ listBehind: true }, '', url);
  };

  // Below md the thread and the list are not side by side.
  const backToList = () => {
    if (window.history.state?.listBehind) router.back();
    // Came straight to the dialogue (from an ad or a notification): the list takes its place.
    else window.history.replaceState(null, '', '/me/messages');
  };

  // On a phone the dialogue takes the place of a list that may be scrolled down: show it from its header.
  const boxRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = boxRef.current;
    if (!activeId || !box || window.matchMedia('(min-width: 48rem)').matches) return;
    if (box.getBoundingClientRect().top < 0) box.scrollIntoView({ block: 'start' });
  }, [activeId]);

  if (loading || !user) return <LoadingState />;

  return (
    <div className="max-w-5xl mx-auto">
      <CabinetBackLink />
      <h1 className="text-2xl font-medium text-foreground mb-4">Повідомлення</h1>

      {composer.notVerified && <EmailNotVerified className="mb-3" />}
      {error && (
        <div role="alert" className="mb-3 text-sm text-destructive bg-destructive/10 border border-destructive/40 rounded-lg px-4 py-2">
          {error}
          <button type="button" aria-label="Закрити" className="ml-2 underline" onClick={() => setError('')}>×</button>
        </div>
      )}

      {/* A set height: a long dialogue scrolls inside, the page stays where it is. */}
      <div ref={boxRef} className={`flex scroll-mt-2 border border-border rounded-2xl overflow-hidden bg-card min-h-[480px] md:h-[min(75dvh,44rem)] ${activeId ? 'h-[80dvh]' : ''}`}>
        {/* Conversation list */}
        <ConversationList list={list} activeId={activeId} onSelect={selectConversation} />

        {/* Thread */}
        <div className={`${activeId ? 'flex' : 'hidden md:flex'} flex-1 min-w-0 flex-col overflow-y-auto`}>
          {!activeId ? (
            <div className="flex-1 flex items-center justify-center text-muted-foreground text-sm">
              Оберіть діалог
            </div>
          ) : loadingThread ? (
            <LoadingState size="md" />
          ) : threadError ? (
            <div className="p-4">
              <button type="button" onClick={backToList} className="md:hidden mb-3 min-h-11 text-sm text-link hover:underline">← Назад</button>
              {threadError instanceof ApiError && (threadError.status === 404 || threadError.status === 403) ? (
                <EmptyState title="Немає доступу до цієї розмови" hint="Розмову не знайдено або ви не її учасник." />
              ) : (
                <ErrorState error={threadError} onRetry={() => openConversation(activeId)} />
              )}
            </div>
          ) : active ? (
            <ThreadView
              conversation={active}
              userId={user.id}
              activeId={activeId}
              thread={thread}
              composer={composer}
              block={block}
              confirmBlock={confirmBlock}
              setConfirmBlock={setConfirmBlock}
              onBack={backToList}
              onSend={handleSend}
            />
          ) : null}
        </div>
      </div>
    </div>
  );
}
