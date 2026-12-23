'use client';
import { isPlainEnter } from '@/lib/keyboard';
import { useEffect, useState, useRef, useCallback } from 'react';
import { useRequireAuth } from '@/lib/use-require-auth';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { getConversations, getConversation, sendMessage, setConversationBlock } from '@/api/messages';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import { Button } from '@/components/shadcn/button';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import { ApiError, getErrorMessage } from '@/lib/errors';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import ScamWarningBanner from '@/components/trust/ScamWarningBanner';
import MessageWarnings from '@/components/messaging/MessageWarnings';
import { isEmailNotVerified } from '@/lib/email-verify';
import { useVisibleInterval } from '@/lib/useVisibleInterval';
import { timeAgo } from '@/lib/format';
import type { ConversationSummary, ConversationDetail, ChatMessage } from '@/lib/types';

/** 4.7: зрозумілий текст помилки відправки; 400 з полем text — під полем вводу. */
function sendErrorText(err: unknown): { field?: string; general?: string } {
  if (err instanceof ApiError) {
    if (err.status === 429) return { general: 'Забагато повідомлень, зачекайте' };
    const data = err.data as { text?: string[]; detail?: string } | null;
    if (err.status === 400 && data?.text?.length) return { field: data.text.join(' ') };
    if (err.status < 500 && typeof data?.detail === 'string') return { general: data.detail };
  }
  return { general: getErrorMessage(err) };
}

/** Опитування дає останню порцію: раніше підвантажені повідомлення зберігаємо. */
function mergeLatest(prev: ChatMessage[], latest: ChatMessage[]): ChatMessage[] {
  if (!latest.length) return prev;
  const firstId = latest[0].id;
  return [...prev.filter(m => m.id < firstId), ...latest];
}

export default function MessagesPage() {
  const { user, loading } = useRequireAuth();
  const searchParams = useSearchParams();
  const router = useRouter();

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [convPage, setConvPage] = useState(1);
  const [hasMoreConvs, setHasMoreConvs] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadingEarlier, setLoadingEarlier] = useState(false);
  const [fieldError, setFieldError] = useState('');
  const [active, setActive] = useState<ConversationDetail | null>(null);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [loadingConvs, setLoadingConvs] = useState(true);
  const [loadingThread, setLoadingThread] = useState(false);
  const [error, setError] = useState('');
  const [notVerified, setNotVerified] = useState(false);
  const [convError, setConvError] = useState<unknown>(null);
  const [threadError, setThreadError] = useState<unknown>(null);
  const [confirmBlock, setConfirmBlock] = useState(false);
  const [blockBusy, setBlockBusy] = useState(false);
  // Changes with every opened or closed dialogue: a late answer must not replace the one on the screen.
  const threadVersion = useRef(0);
  // A poll answer requested before the block changed still carries the old state.
  const blockVersion = useRef(0);
  // Block and unblock replace each other: focus moves to the button that took the pressed one's place.
  const focusBlockButton = useRef(false);
  const blockButtonRef = useRef<HTMLButtonElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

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
    setActiveId(id);
    setConfirmBlock(false);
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
  }, []);

  // open conv from URL param ?conv=<id>
  useEffect(() => {
    const convId = searchParams.get('conv');
    if (convId && user) {
      void openConversation(Number(convId));
    }
  }, [searchParams, user, openConversation]);

  // poll active thread every 15s (пауза на прихованій вкладці, негайний запит при поверненні)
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
        prev.map(c =>
          c.id === activeId
            ? { ...c, unread_count: 0, last_message_at: data.last_message_at, last_message_text: data.messages.at(-1)?.text.slice(0, 100) ?? c.last_message_text }
            : c
        )
      );
    }).catch(() => {
      // Фоновий опитувальник: помилку не показуємо, наступний цикл повторить запит.
    });
  }, [activeId]);
  useVisibleInterval(pollThread, 15000, !!activeId);

  // scroll to bottom when messages change
  useEffect(() => {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    bottomRef.current?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth' });
  }, [active?.messages.length]);

  const handleSend = async () => {
    if (!text.trim() || !activeId || sending) return;
    setSending(true);
    setNotVerified(false);
    setFieldError('');
    try {
      const msg = await sendMessage(activeId, text.trim());
      setText('');
      setActive(prev => prev && prev.id === activeId ? { ...prev, messages: [...prev.messages, msg] } : prev);
      setConversations(prev =>
        prev.map(c =>
          c.id === activeId ? { ...c, last_message_text: msg.text.slice(0, 100), last_message_at: msg.created_at } : c
        )
      );
    } catch (err) {
      if (isEmailNotVerified(err)) setNotVerified(true);
      else {
        // Текст у полі не очищаємо: користувач виправляє і надсилає знову.
        const { field, general } = sendErrorText(err);
        if (field) setFieldError(field);
        if (general) setError(general);
      }
    } finally {
      setSending(false);
    }
  };

  const changeBlock = async (blocked: boolean) => {
    if (!active) return;
    const id = active.id;
    const thread = threadVersion.current;
    setBlockBusy(true);
    setError('');
    try {
      const block = await setConversationBlock(id, blocked);
      blockVersion.current += 1;
      focusBlockButton.current = thread === threadVersion.current;
      setActive(prev => (prev && prev.id === id ? { ...prev, block } : prev));
    } catch (e) {
      setError(getErrorMessage(e));
    } finally {
      setBlockBusy(false);
      setConfirmBlock(false);
    }
  };

  useEffect(() => {
    if (!focusBlockButton.current) return;
    focusBlockButton.current = false;
    blockButtonRef.current?.focus();
  }, [active?.block.blocked_by_me]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (isPlainEnter(e) && !e.shiftKey) { e.preventDefault(); void handleSend(); }
  };

  // На < md тред і список не стоять поруч: «назад» скидає активний діалог і ?conv=.
  const backToList = () => {
    threadVersion.current += 1;
    setLoadingThread(false);
    setActiveId(null);
    setActive(null);
    setConfirmBlock(false);
    router.push('/me/messages');
  };

  if (loading || !user) return <LoadingState />;

  const otherName = active?.participants.find(p => p.id !== user.id)?.display_name ?? 'Співрозмовник';

  return (
    <div className="max-w-5xl mx-auto">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/me" className="hover:text-link">Кабінет</Link>
        <span>/</span>
        <span>Повідомлення</span>
      </div>
      <h1 className="text-xl font-medium text-foreground mb-4">Повідомлення</h1>

      {notVerified && <EmailNotVerified className="mb-3" />}
      {error && (
        <div role="alert" className="mb-3 text-sm text-destructive bg-destructive/10 border border-destructive/40 rounded-lg px-4 py-2">
          {error}
          <button className="ml-2 underline" onClick={() => setError('')}>×</button>
        </div>
      )}

      <div className="flex border border-border rounded-2xl overflow-hidden bg-card" style={{ minHeight: 480 }}>
        {/* Conversation list */}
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
              <EmptyState title="Немає діалогів." hint="Напишіть продавцю з картки оголошення." />
            </div>
          ) : (
            <ul className="flex-1 overflow-y-auto divide-y divide-border">
              {conversations.map(conv => (
                <li key={conv.id}>
                  <button
                    onClick={() => openConversation(conv.id)}
                    className={`w-full text-left px-4 py-3 hover:bg-link/10 transition-colors ${activeId === conv.id ? 'bg-link/10 border-l-2 border-primary' : ''}`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-medium text-foreground text-sm truncate">
                        {conv.other_participant?.display_name || 'Менеджер'}
                      </span>
                      {conv.unread_count > 0 && (
                        <span className="bg-primary text-primary-foreground text-xs font-medium rounded-full px-1.5 py-0.5 min-w-[20px] text-center">
                          {conv.unread_count}
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-link truncate mt-0.5">{conv.subject_title}</div>
                    <div className="text-xs text-muted-foreground truncate mt-0.5">{conv.last_message_text}</div>
                    <div className="text-xs text-muted-foreground mt-0.5">{timeAgo(conv.last_message_at)}</div>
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

        {/* Thread */}
        <div className={`${activeId ? 'flex' : 'hidden md:flex'} flex-1 min-w-0 flex-col`}>
          {!activeId ? (
            <div className="flex-1 flex items-center justify-center text-muted-foreground text-sm">
              Оберіть діалог
            </div>
          ) : loadingThread ? (
            <LoadingState size="md" />
          ) : threadError ? (
            <div className="p-4">
              <button type="button" onClick={backToList} className="md:hidden mb-3 text-sm text-link hover:underline">← Діалоги</button>
              {threadError instanceof ApiError && (threadError.status === 404 || threadError.status === 403) ? (
                <EmptyState title="Немає доступу до цієї розмови" hint="Розмову не знайдено або ви не її учасник." />
              ) : (
                <ErrorState error={threadError} onRetry={() => openConversation(activeId)} />
              )}
            </div>
          ) : active ? (
            <>
              {/* Thread header */}
              <div className="px-3 sm:px-5 py-3 border-b border-border flex items-center gap-3">
                <button
                  type="button"
                  onClick={backToList}
                  className="md:hidden shrink-0 text-sm text-link hover:underline min-h-8"
                >
                  ← Діалоги
                </button>
                <div className="min-w-0">
                  <div className="font-medium text-foreground text-sm">{active.subject_title}</div>
                  <Link href={active.subject_url} className="text-xs text-link hover:underline">
                    Переглянути оголошення →
                  </Link>
                </div>
                {active.block.can_block && !active.block.blocked_by_me && (
                  <button
                    ref={blockButtonRef}
                    type="button"
                    onClick={() => setConfirmBlock(true)}
                    className="ml-auto shrink-0 min-h-8 text-xs text-muted-foreground hover:text-destructive transition-colors"
                  >
                    Заблокувати
                  </button>
                )}
                <button
                  onClick={() => openConversation(activeId)}
                  className={`${active.block.can_block && !active.block.blocked_by_me ? '' : 'ml-auto '}text-xs text-muted-foreground hover:text-foreground transition-colors`}
                  title="Оновити"
                  aria-label="Оновити діалог"
                >
                  <span aria-hidden="true">↻</span>
                </button>
              </div>

              {/* Messages */}
              <div role="log" aria-live="polite" aria-relevant="additions" className="flex-1 overflow-y-auto px-5 py-4 space-y-3">
                {active.has_earlier && (
                  <div className="text-center">
                    <button type="button" onClick={loadEarlier} disabled={loadingEarlier}
                      className="text-xs text-link hover:underline disabled:opacity-50">
                      {loadingEarlier ? 'Завантаження…' : 'Завантажити раніші'}
                    </button>
                  </div>
                )}
                {active.messages.length === 0 ? (
                  <div className="text-center text-muted-foreground text-sm mt-8">Немає повідомлень</div>
                ) : (
                  active.messages.map(msg => {
                    const isMine = msg.sender === user.id;
                    return (
                      <div key={msg.id} className={`flex ${isMine ? 'justify-end' : 'justify-start'}`}>
                        <div className={`max-w-[85%] sm:max-w-[70%] rounded-2xl px-4 py-2 text-sm ${isMine ? 'bg-primary text-primary-foreground' : 'bg-muted text-foreground'}`}>
                          {!isMine && (
                            <div className="text-xs font-medium mb-1 text-muted-foreground">{msg.sender_name}</div>
                          )}
                          <p className="whitespace-pre-wrap break-words">{msg.text}</p>
                          <MessageWarnings kinds={msg.warnings ?? []} />
                          <div className={`text-xs mt-1 ${isMine ? 'text-primary-foreground/70' : 'text-muted-foreground'} text-right`}>
                            {timeAgo(msg.created_at)}
                            {isMine && msg.read_at && <span className="ml-1">✓</span>}
                          </div>
                        </div>
                      </div>
                    );
                  })
                )}
                <div ref={bottomRef} />
              </div>

              {/* 8.6: банер передоплати над полем вводу — лише в діалогах про оголошення частників. */}
              {active.subject_url?.startsWith('/local/') && <ScamWarningBanner className="mx-5 mt-3" />}

              {/* Input */}
              {active.block.blocked_by_me ? (
                <div className="px-5 py-3 border-t border-border flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm text-muted-foreground">Ви заблокували цього користувача.</p>
                  <Button
                    ref={blockButtonRef}
                    type="button"
                    variant="outline"
                    disabled={blockBusy}
                    onClick={() => changeBlock(false)}
                  >
                    Розблокувати
                  </Button>
                </div>
              ) : (
                <div className="px-5 py-3 border-t border-border flex gap-2 items-end">
                  <div className="flex-1">
                    <textarea
                      value={text}
                      onChange={e => setText(e.target.value)}
                      onKeyDown={handleKeyDown}
                      aria-label="Повідомлення" placeholder="Написати повідомлення… (Enter — надіслати)"
                      aria-invalid={!!fieldError}
                      rows={2}
                      className="w-full border border-border rounded-xl px-3 py-2 text-sm resize-none focus:outline-none focus:ring-2 focus:ring-ring"
                    />
                    {fieldError && <p role="alert" className="text-xs text-destructive mt-1">{fieldError}</p>}
                  </div>
                  <button
                    onClick={handleSend}
                    disabled={!text.trim() || sending}
                    className="bg-primary hover:bg-primary disabled:opacity-40 text-primary-foreground font-medium px-4 py-2 rounded-xl text-sm transition-colors"
                  >
                    {sending ? '…' : 'Надіслати'}
                  </button>
                </div>
              )}
              <ConfirmDialog
                open={confirmBlock}
                title="Заблокувати користувача?"
                message={`${otherName} не зможе писати вам і пропонувати нові угоди. Уже запропоновані угоди та листування збережуться, розблокувати можна будь-коли.`}
                confirmLabel="Заблокувати"
                busy={blockBusy}
                onConfirm={() => changeBlock(true)}
                onCancel={() => setConfirmBlock(false)}
              />
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
