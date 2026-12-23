'use client';
import { useCallback, useRef, useState } from 'react';
import { getErrorMessage } from '@/lib/errors';
import type { PaginatedResponse } from '@/lib/types';

/**
 * «Show more» list over a DRF page-number endpoint. `fetchPage` must be stable (a module-level API function or a
 * memoized one). A new `fetchPage` is another list: the hook is busy until `load` has brought it, and a late answer
 * of the previous one is dropped.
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
  // Whose rows are on screen, and which request is the latest.
  const [source, setSource] = useState(() => fetchPage);
  const version = useRef(0);

  const load = useCallback(() => {
    const request = ++version.current;
    setBusy(true);
    setError(null);
    setMoreError(null);
    void fetchPage(1)
      .then((d) => {
        if (request !== version.current) return;
        setSource(() => fetchPage);
        pageSize.current = Math.max(1, d.results.length);
        setItems(d.results);
        setHasNext(Boolean(d.next));
      })
      .catch((e: unknown) => {
        if (request !== version.current) return;
        setSource(() => fetchPage);
        setError(e);
      })
      .finally(() => {
        if (request === version.current) setBusy(false);
      });
  }, [fetchPage]);

  const loadMore = async () => {
    const request = version.current;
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
      if (request !== version.current) return;
      setItems((prev) => [...prev, ...fresh]);
      setHasNext(Boolean(data.next));
    } catch (e) {
      setMoreError(getErrorMessage(e));
    } finally {
      setLoadingMore(false);
    }
  };

  return {
    items, setItems, hasNext, busy: busy || source !== fetchPage, error, load, loadMore, loadingMore, moreError,
  };
}
