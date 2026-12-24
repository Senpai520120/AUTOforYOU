'use client';
import { useEffect, useRef } from 'react';
import { usePathname } from 'next/navigation';
import { markNavigated } from '@/lib/nav-history';

export default function NavigationTracker() {
  const pathname = usePathname();
  const previous = useRef(pathname);
  useEffect(() => {
    if (previous.current !== pathname) markNavigated();
    previous.current = pathname;
  }, [pathname]);
  return null;
}
