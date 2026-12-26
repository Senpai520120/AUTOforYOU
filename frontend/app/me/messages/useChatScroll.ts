import { useEffect, useLayoutEffect, useRef } from 'react';
import type { ConversationDetail } from '@/lib/types';

// A reader this close to the end of the dialogue is taken to a new message.
const NEAR_END_PX = 120;

/** Scrolls the message area of the open dialogue, never the page around it. */
export function useChatScroll(active: ConversationDetail | null, userId: number | undefined) {
  const logRef = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  // What was on the screen last: tells a new message from the earlier ones and from another dialogue.
  const shown = useRef<{ id?: number; first?: number; last?: number; height: number }>({ height: 0 });
  const id = active?.id;

  // On every render, so the height to compare with is never an old one.
  useLayoutEffect(() => {
    const log = logRef.current;
    const lastMessage = active?.messages.at(-1);
    const before = shown.current;
    const now = { id, first: active?.messages[0]?.id, last: lastMessage?.id, height: log?.scrollHeight ?? 0 };
    shown.current = now;
    if (!log) return;
    if (before.id !== now.id) {
      atEnd.current = true;
      log.scrollTop = now.height;
    } else if (before.last !== now.last) {
      // A reader of older messages stays where they are, unless the new one is their own.
      const isMine = lastMessage && (lastMessage.is_me ?? lastMessage.sender === userId);
      if (!isMine && !atEnd.current) return;
      const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      log.scrollTo({ top: now.height, behavior: reduce ? 'auto' : 'smooth' });
    } else if (before.first !== now.first) {
      // Earlier messages went in above: keep the one being read in its place.
      log.scrollTop += now.height - before.height;
    }
  });

  useEffect(() => {
    const log = logRef.current;
    if (!log) return;
    const onScroll = () => {
      atEnd.current = log.scrollHeight - log.scrollTop - log.clientHeight <= NEAR_END_PX;
    };
    // The banner, photos of a new message or a turned phone resize the area: its end stays in view.
    const observer = new ResizeObserver(() => {
      shown.current.height = log.scrollHeight;
      if (atEnd.current) log.scrollTop = log.scrollHeight;
    });
    log.addEventListener('scroll', onScroll, { passive: true });
    observer.observe(log);
    return () => {
      log.removeEventListener('scroll', onScroll);
      observer.disconnect();
    };
  }, [id]);

  return logRef;
}
