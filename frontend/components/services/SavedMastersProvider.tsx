'use client';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { servicesApi } from '@/api/services';
import { useAuth } from '@/lib/auth-context';
import type { SaveState, SaveStatus } from '@/lib/services';

type Known = Record<number, SaveState & { own?: boolean }>;

interface SavedMasters {
  state: (proId: number) => Known[number] | undefined;
  toggle: (proId: number) => Promise<void>;
}

const SavedMastersContext = createContext<SavedMasters | null>(null);

export const useSavedMasters = () => useContext(SavedMastersContext);

/**
 * The visitor's own state of the masters on a page, in one request. The server renders these pages from a cached
 * anonymous answer, so what is personal is asked for here, after sign-in is known.
 */
export default function SavedMastersProvider({ ids, children }: { ids: number[]; children: ReactNode }) {
  const userId = useAuth().user?.id;
  const query = ids.join(',');
  // Both are tied to the account: after sign-out or another sign-in nothing of the previous one is shown.
  const [fetched, setFetched] = useState<{ userId?: number; rows: Known }>({ rows: {} });
  const [changed, setChanged] = useState<{ userId?: number; rows: Known }>({ rows: {} });

  useEffect(() => {
    if (!userId || !query) return;
    let cancelled = false;
    servicesApi.saveStatus(query)
      .then((list: SaveStatus[]) => {
        if (!cancelled) setFetched({ userId, rows: Object.fromEntries(list.map(row => [row.id, row])) });
      })
      .catch(() => {
        // Not critical: the buttons stay «Зберегти», and saving twice is not an error.
      });
    return () => { cancelled = true; };
  }, [userId, query]);

  const state = useCallback((proId: number) => {
    if (!userId) return undefined;
    // What the visitor has just done wins over a status answer that arrives later.
    const own = fetched.userId === userId ? fetched.rows[proId] : undefined;
    const fresh = changed.userId === userId ? changed.rows[proId] : undefined;
    return fresh ? { ...own, ...fresh } : own;
  }, [userId, fetched, changed]);

  const toggle = useCallback(async (proId: number) => {
    const next = state(proId)?.saved ? await servicesApi.unsave(proId) : await servicesApi.save(proId);
    setChanged(prev => ({ userId, rows: { ...(prev.userId === userId ? prev.rows : {}), [proId]: next } }));
  }, [state, userId]);

  const value = useMemo(() => ({ state, toggle }), [state, toggle]);
  return <SavedMastersContext.Provider value={value}>{children}</SavedMastersContext.Provider>;
}
