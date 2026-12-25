'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { getErrorMessage } from '@/lib/errors';
import type { PaginatedResponse } from '@/lib/types';

type Kept<T> = { items: T[]; hasNext: boolean; pageSize: number };

/** Rows of the lists left in this browser tab, by `keepAs`. Filled only by effects, so it stays empty on the server. */
const keptLists = new Map<string, Kept<unknown>>();

/**
 * «Show more» list over a DRF page-number endpoint. `fetchPage` must be stable (a module-level API function or a
 * memoized one). A new `fetchPage` is another list: the hook is busy until `load` has brought it, and a late answer
 * of the previous one is dropped.
 *
 * The next page number is derived from how many rows are on screen, not from the last loaded page: when a row is
 * removed, the later rows shift one position up, and «last page + 1» would skip one of them.
 *
 * `keepAs` (the list and whose it is) makes «Back» return to the same place. As on the server-rendered catalog, the
 * rows have to be there at the first render, or there is nothing to scroll to: they are taken from the previous visit
 * and every page that was shown is read again in place.
 */
export function usePaginatedList<T extends { id: number }>(
  fetchPage: (page: number) => Promise<PaginatedResponse<T>>,
  keepAs?: string,
) {
  const [kept] = useState(() => (keepAs ? keptLists.get(keepAs) as Kept<T> | undefined : undefined));
  const [items, setItems] = useState<T[]>(kept?.items ?? []);
  const [hasNext, setHasNext] = useState(kept?.hasNext ?? false);
  const [busy, setBusy] = useState(!kept);
  const [error, setError] = useState<unknown>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);
  const pageSize = useRef(kept?.pageSize ?? 1);
  // Pages to read again for the rows shown from the previous visit; 0 - an ordinary load.
  const keptPages = useRef(kept ? Math.ceil(kept.items.length / kept.pageSize) : 0);
  // Whose rows are on screen, and which request is the latest.
  const [source, setSource] = useState(() => fetchPage);
  const version = useRef(0);

  const readPages = useCallback(async (pages: number) => {
    let data = await fetchPage(1);
    const size = Math.max(1, data.results.length);
    const rows = [...data.results];
    for (let page = 2; page <= pages && data.next; page += 1) {
      data = await fetchPage(page);
      rows.push(...data.results);
    }
    return { rows, size, next: Boolean(data.next) };
  }, [fetchPage]);

  const load = useCallback(() => {
    const request = ++version.current;
    const pages = keptPages.current;
    setBusy(pages === 0);
    setError(null);
    setMoreError(null);
    void readPages(pages)
      .then(({ rows, size, next }) => {
        if (request !== version.current) return;
        keptPages.current = 0;
        setSource(() => fetchPage);
        pageSize.current = size;
        setItems(rows);
        setHasNext(next);
      })
      .catch((e: unknown) => {
        if (request !== version.current) return;
        setSource(() => fetchPage);
        setError(e);
      })
      .finally(() => {
        if (request === version.current) setBusy(false);
      });
  }, [fetchPage, readPages]);

  const stale = busy || source !== fetchPage;
  useEffect(() => {
    if (keepAs && !stale && !error) keptLists.set(keepAs, { items, hasNext, pageSize: pageSize.current });
  }, [keepAs, stale, error, items, hasNext]);

  /**
   * Reads the shown pages again without a spinner, after an action that may have changed other rows.
   * A failure is the caller's to show: the rows stay.
   */
  const refresh = async () => {
    const request = ++version.current;
    const { rows, size, next } = await readPages(Math.ceil(items.length / pageSize.current));
    if (request !== version.current) return;
    pageSize.current = size;
    setItems(rows);
    setHasNext(next);
  };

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
    items, setItems, hasNext, busy: stale, error, load, refresh, loadMore, loadingMore, moreError,
  };
}
