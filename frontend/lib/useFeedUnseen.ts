'use client';
import { useCallback, useEffect, useState } from 'react';
import { usePathname } from 'next/navigation';
import { servicesApi } from '@/api/services';
import { useVisibleInterval } from '@/lib/useVisibleInterval';

const FEED_PATH = '/me/master-requests/feed';

/** Fresh requests waiting in the master's feed; 0 on the feed itself and when the server refuses. */
export function useFeedUnseen(enabled: boolean): number {
  const pathname = usePathname();
  const [count, setCount] = useState(0);
  const load = useCallback(() => {
    // 404 until the profile is published.
    servicesApi.feedUnseen().then(d => setCount(d.count)).catch(() => setCount(0));
  }, []);
  useEffect(() => { if (enabled) load(); }, [enabled, pathname, load]);
  useVisibleInterval(load, 30000, enabled);
  return enabled && pathname !== FEED_PATH ? count : 0;
}
