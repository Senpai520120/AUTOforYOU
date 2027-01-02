'use client';
import { useEffect, useRef, useState } from 'react';
import { usePathname } from 'next/navigation';
import { FLASH_KEY } from '@/lib/deletion';

/** The waiting message, taken out so that a reload does not show it again. */
function takeFlash(): string {
  try {
    const value = window.sessionStorage.getItem(FLASH_KEY);
    window.sessionStorage.removeItem(FLASH_KEY);
    return value ?? '';
  } catch {
    return '';
  }
}

/** The message of `setFlash` on the page it was meant for; the next navigation takes it away. */
export function useFlash() {
  // The layout stays mounted through client navigations, so the route is what announces a new page.
  const pathname = usePathname();
  const [text, setText] = useState('');
  const shownAt = useRef<string | null>(null);

  useEffect(() => {
    const next = takeFlash();
    if (next) shownAt.current = pathname;
    // The same page again (React repeats effects in development) keeps the message already taken.
    else if (shownAt.current === pathname) return;
    setText(next);
  }, [pathname]);

  return { text, dismiss: () => setText('') };
}
