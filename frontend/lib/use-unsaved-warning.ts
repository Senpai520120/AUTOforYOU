'use client';
import { useEffect, useRef } from 'react';

/**
 * While `current` is true the browser asks before the page is closed or reloaded. A ref, not a state: it is set
 * to false right before leaving on purpose, and that must work at once.
 */
export function useUnsavedWarning() {
  const unsaved = useRef(false);
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (unsaved.current) event.preventDefault(); };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, []);
  return unsaved;
}
