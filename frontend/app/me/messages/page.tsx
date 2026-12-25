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
import { ApiError, getErrorMessage, tooManyMessagesText } from '@/lib/errors';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import ScamWarningBanner from '@/components/trust/ScamWarningBanner';
import MessagePhotos from '@/components/messaging/MessagePhotos';
import MessageWarnings from '@/components/messaging/MessageWarnings';
import PhotoAttach from '@/components/messaging/PhotoAttach';
import ReportButton from '@/components/reports/ReportButton';
import { isEmailNotVerified } from '@/lib/email-verify';
import { useVisibleInterval } from '@/lib/useVisibleInterval';
import { timeAgo } from '@/lib/format';
import type { ConversationSummary, ConversationDetail, ChatMessage } from '@/lib/types';
import CabinetBackLink from '@/components/ui/CabinetBackLink';

/** 4.7: зрозумілий текст помилки відправки; 400 з полем text — під полем вводу. */
function sendErrorText(err: unknown): { field?: string; general?: string } {
  if (err instanceof ApiError) {
    if (err.status === 429) return { general: tooManyMessagesText(err.data) };
    // nginx refuses the whole request before the API sees it.
    if (err.status === 413) return { field: 'Фото разом завеликі: надішліть менше за один раз.' };
    const data = err.data as { text?: string[]; images?: string[]; detail?: string } | null;
    const fields = [...(data?.text ?? []), ...(data?.images ?? [])];
    if (err.status === 400 && fields.length) return { field: fields.join(' ') };
    if (err.status < 500 && typeof data?.detail === 'string') return { general: data.detail };
  }
  return { general: getErrorMessage(err) };
}

/** The line of a dialog in the list; the server says the same for a message of photos only. */
const preview = (message: ChatMessage) => message.text.slice(0, 100) || 'Фото';

const ROLE_LABELS = { master: 'Майстер', seller: 'Продавець', dealer: 'Дилер', user: 'Користувач', '': '' } as const;

/** Опитування дає останню порцію: раніше підвантажені повідомлення зберігаємо. */
function mergeLatest(prev: ChatMessage[], latest: ChatMessage[]): ChatMessage[] {
  if (!latest.length) return prev;
  const [firstId, lastId] = [latest[0].id, latest[latest.length - 1].id];
  // A message sent while the poll was on its way is newer than its answer: it stays until the next one.
  return [...prev.filter(m => m.id < firstId), ...latest, ...prev.filter(m => m.id > lastId)];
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
  // The open dialogue lives in the URL, so «Back» closes it.
  const activeId = Number(searchParams.get('conv')) || null;
  const [text, setText] = useState('');
  const [photos, setPhotos] = useState<File[]>([]);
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
  const activeIdRef = useRef<number | null>(null);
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
    // «Оновити» keeps what waits to be sent; another dialog must not get it.
    if (id !== activeIdRef.current) {
      setText('');
      setPhotos([]);
    }
    activeIdRef.current = id;
    setError('');
    setFieldError('');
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

  useEffect(() => {
    if (activeId && user) void openConversation(activeId);
  }, [activeId, user, openConversation]);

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
        prev.map(c => {
          if (c.id !== activeId) return c;
          // The answer may be older than a message sent meanwhile; the list then keeps the newer one.
          if (data.last_message_at < c.last_message_at) return { ...c, unread_count: 0 };
          return { ...c, unread_count: 0, last_message_at: data.last_message_at, last_message_text: data.messages.length ? preview(data.messages[data.messages.length - 1]) : c.last_message_text };
        })
      );
    }).catch(() => {
      // Фоновий опитувальник: помилку не показуємо, наступний цикл повторить запит.
    });
  }, [activeId]);
  useVisibleInterval(pollThread, 15000, !!activeId);

  // To the bottom for a new message only: the earlier ones are loaded to be read from where they are.
  const lastMessageId = active?.messages.at(-1)?.id;
  useEffect(() => {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    bottomRef.current?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth' });
  }, [lastMessageId]);

  const handleSend = async () => {
    if ((!text.trim() && !photos.length) || !activeId || sending) return;
    const [sentText, sentPhotos] = [text, photos];
    // The dialog may be switched, or the text go on, while the server answers.
    const here = () => activeIdRef.current === activeId;
    setSending(true);
    setNotVerified(false);
    setError('');
    setFieldError('');
    try {
      const msg = await sendMessage(activeId, text.trim(), photos);
      if (here()) {
        setText(now => (now.startsWith(sentText) ? now.slice(sentText.length).trimStart() : now));
        setPhotos(now => (now === sentPhotos ? [] : now));
      }
      setActive(prev => prev && prev.id === activeId ? {
        ...prev,
        messages: prev.messages.some(m => m.id === msg.id) ? prev.messages : [...prev.messages, msg],
        messages_left: prev.messages_left === null ? null : Math.max(prev.messages_left - 1, 0),
      } : prev);
      setConversations(prev =>
        prev.map(c =>
          c.id === activeId ? { ...c, last_message_text: preview(msg), last_message_at: msg.created_at } : c
        )
      );
    } catch (err) {
      if (isEmailNotVerified(err)) setNotVerified(true);
      else {
        // Текст у полі не очищаємо: користувач виправляє і надсилає знову.
        const { field, general } = sendErrorText(err);
        if (!here()) setError(`Повідомлення в попередньому діалозі не надіслано. ${field || general}`);
        else {
          if (field) setFieldError(field);
          if (general) setError(general);
        }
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

  if (loading || !user) return <LoadingState />;

  const other = active?.participants.find(p => (p.is_me === undefined ? p.id !== user.id : !p.is_me));
  const otherName = other?.display_name ?? 'Співрозмовник';
  // Першому автору особистого діалогу до відповіді: лише текст, кілька повідомлень.
  const waiting = active?.messages_left ?? null;

  return (
    <div className="max-w-5xl mx-auto">
      <CabinetBackLink />
      <h1 className="text-2xl font-medium text-foreground mb-4">Повідомлення</h1>

      {notVerified && <EmailNotVerified className="mb-3" />}
      {error && (
        <div role="alert" className="mb-3 text-sm text-destructive bg-destructive/10 border border-destructive/40 rounded-lg px-4 py-2">
          {error}
          <button type="button" aria-label="Закрити" className="ml-2 underline" onClick={() => setError('')}>×</button>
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
              <EmptyState title="Немає діалогів." hint="Напишіть продавцю з картки оголошення або майстру з його сторінки."
                action={{ label: 'Відкрити оголошення', href: '/ua' }} />
            </div>
          ) : (
            <ul className="flex-1 overflow-y-auto divide-y divide-border">
              {conversations.map(conv => (
                <li key={conv.id}>
                  <button
                    onClick={() => selectConversation(conv.id)}
                    className={`w-full text-left px-4 py-3 hover:bg-link/10 transition-colors ${activeId === conv.id ? 'bg-link/10 border-l-2 border-primary' : ''}`}
                  >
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
              <button type="button" onClick={backToList} className="md:hidden mb-3 min-h-11 text-sm text-link hover:underline">← Назад</button>
              {threadError instanceof ApiError && (threadError.status === 404 || threadError.status === 403) ? (
                <EmptyState title="Немає доступу до цієї розмови" hint="Розмову не знайдено або ви не її учасник." />
              ) : (
                <ErrorState error={threadError} onRetry={() => openConversation(activeId)} />
              )}
            </div>
          ) : active ? (
            <>
              {/* Thread header */}
              <div className="px-3 sm:px-5 py-3 border-b border-border flex flex-wrap items-center gap-x-3 gap-y-1">
                <button
                  type="button"
                  onClick={backToList}
                  className="md:hidden shrink-0 text-sm text-link hover:underline min-h-11"
                >
                  ← Назад
                </button>
                {active.kind === 'direct' ? (
                  <div className="min-w-0">
                    <span className="block font-medium text-foreground text-sm break-words">{otherName}</span>
                    <span className="block text-xs text-muted-foreground">
                      {[other && ROLE_LABELS[other.role ?? ''], active.subject_title].filter(Boolean).join(' · ')}
                    </span>
                    {active.subject_url && (
                      <Link href={active.subject_url} className="inline-flex min-h-11 items-center text-xs text-link hover:underline">
                        Переглянути сторінку →
                      </Link>
                    )}
                  </div>
                ) : (
                  <Link href={active.subject_url} className="group min-w-0">
                    <span className="block font-medium text-foreground text-sm group-hover:text-link">{active.subject_title}</span>
                    <span className="block text-xs text-link group-hover:underline">Переглянути оголошення →</span>
                  </Link>
                )}
                {/* Only a dialogue between private people has someone to complain about, as with blocking. */}
                {active.block.can_block && (
                  <ReportButton key={active.id} conversationId={active.id} className="ml-auto shrink-0" />
                )}
                {active.block.can_block && !active.block.blocked_by_me && (
                  <button
                    ref={blockButtonRef}
                    type="button"
                    onClick={() => setConfirmBlock(true)}
                    className="shrink-0 min-h-11 text-xs text-muted-foreground hover:text-destructive transition-colors"
                  >
                    Заблокувати
                  </button>
                )}
                <button
                  onClick={() => openConversation(activeId)}
                  className={`${active.block.can_block ? '' : 'ml-auto '}text-xs text-muted-foreground hover:text-foreground transition-colors`}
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
                    const isMine = msg.is_me ?? msg.sender === user.id;
                    return (
                      <div key={msg.id} className={`flex ${isMine ? 'justify-end' : 'justify-start'}`}>
                        <div className={`max-w-[85%] sm:max-w-[70%] rounded-2xl px-4 py-2 text-sm ${isMine ? 'bg-primary text-primary-foreground' : 'bg-muted text-foreground'}`}>
                          {!isMine && (
                            <div className="text-xs font-medium mb-1 text-muted-foreground">{msg.sender_name}</div>
                          )}
                          <MessagePhotos photos={msg.images} author={isMine ? 'вас' : msg.sender_name} />
                          {msg.text && <p className="whitespace-pre-wrap break-words">{msg.text}</p>}
                          {/* The sender deleted their account: the photos went with it. */}
                          {!msg.text && !msg.images.length && <p className="italic">Фото видалено</p>}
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

              {/* 8.6: банер передоплати над полем вводу — там, де обидва співрозмовники приватні особи. */}
              {(active.kind === 'direct' || active.subject_url?.startsWith('/local/')) && (
                <ScamWarningBanner className="mx-5 mt-3" />
              )}
              {waiting !== null && !active.block.blocked_by_me && (
                <p role="status" className="mx-5 mt-3 text-xs text-muted-foreground">
                  {waiting > 0
                    ? `До першої відповіді можна надіслати ще ${waiting} повідомл. без фото, посилань і контактів.`
                    : 'Зачекайте на відповідь: тоді можна буде писати далі.'}
                </p>
              )}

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
                  <div className="flex-1 min-w-0">
                    {waiting === null && (
                      <PhotoAttach
                        key={activeId}
                        photos={photos}
                        limits={active.photo_limits}
                        disabled={sending}
                        onChange={next => { setPhotos(next); setFieldError(''); }}
                      />
                    )}
                    <textarea
                      value={text}
                      onChange={e => setText(e.target.value)}
                      onKeyDown={handleKeyDown}
                      aria-label="Повідомлення" placeholder="Написати повідомлення… (Enter — надіслати)"
                      aria-invalid={!!fieldError}
                      disabled={waiting === 0}
                      rows={2}
                      className="w-full border border-border rounded-xl px-3 py-2 text-sm resize-none focus:outline-none focus:ring-2 focus:ring-ring"
                    />
                    {fieldError && <p role="alert" className="text-xs text-destructive mt-1">{fieldError}</p>}
                  </div>
                  <button
                    onClick={handleSend}
                    disabled={(!text.trim() && !photos.length) || sending || waiting === 0}
                    className="bg-primary hover:bg-primary disabled:opacity-40 text-primary-foreground font-medium min-h-11 px-4 py-2 rounded-xl text-sm transition-colors"
                  >
                    {sending ? '…' : 'Надіслати'}
                  </button>
                </div>
              )}
              <ConfirmDialog
                open={confirmBlock && activeId === active.id}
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
