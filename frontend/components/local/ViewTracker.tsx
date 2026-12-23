'use client';
import { useEffect, useRef } from 'react';
import { localApi } from '@/api/local';

/** 8.8: counts a view once per opening; server rendering and link prefetch never run it. */
export default function ViewTracker({ listingId }: { listingId: number }) {
  const sent = useRef<number | null>(null);
  useEffect(() => {
    if (sent.current === listingId) return;
    sent.current = listingId;
    // a lost counter must not be noticed by the visitor
    localApi.registerView(listingId).catch(() => undefined);
  }, [listingId]);
  return null;
}
