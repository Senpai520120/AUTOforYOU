'use client';
import { useCallback, useRef, useState } from 'react';
import { getErrorMessage } from '@/lib/errors';
import type { PaginatedResponse } from '@/lib/types';

/**
 * «Show more» list over a DRF page-number endpoint. `fetchPage` must be stable (a module-level API function).
 *
 * The next page number is derived from how many rows are on screen, not from the last loaded page: when a row is
 * removed, the later rows shift one position up, and «last page + 1» would skip one of them.
 */
export function usePaginatedList<T extends { id: number }>(
  fetchPage: (page: number) => Promise<PaginatedResponse<T>>,
) {
  const [items, setItems] = useState<T[]>([]);
  const [hasNext, setHasNext] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);
  const pageSize = useRef(1);

  const load = useCallback(() => {
    setBusy(true);
    setError(null);
    setMoreError(null);
    void fetchPage(1)
      .then((d) => {
        pageSize.current = Math.max(1, d.results.length);
        setItems(d.results);
        setHasNext(Boolean(d.next));
      })
      .catch(setError)
      .finally(() => setBusy(false));
  }, [fetchPage]);

  const loadMore = async () => {
    setMoreError(null);
    setLoadingMore(true);
    try {
      const known = new Set(items.map((item) => item.id));
      let page = Math.floor(items.length / pageSize.current) + 1;
      let data = await fetchPage(page);
      let fresh = data.results.filter((item) => !known.has(item.id));
      // Rows added elsewhere push the known ones down: go on until something new appears.
      while (fresh.length === 0 && data.next) {
        page += 1;
        data = await fetchPage(page);
        fresh = data.results.filter((item) => !known.has(item.id));
      }
      setItems((prev) => [...prev, ...fresh]);
      setHasNext(Boolean(data.next));
    } catch (e) {
      setMoreError(getErrorMessage(e));
    } finally {
      setLoadingMore(false);
    }
  };

  return { items, setItems, hasNext, busy, error, load, loadMore, loadingMore, moreError };
}
