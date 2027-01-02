'use client';
import { useRef, useState, type CSSProperties, type MouseEvent, type ReactElement } from 'react';
import { usePathname } from 'next/navigation';
import CabinetNav from '@/components/layout/CabinetNav';
import { Popover, PopoverAnchor, PopoverContent, PopoverTrigger } from '@/components/shadcn/popover';
import { ACCOUNT_MENU_LABELS } from '@/lib/labels';
import type { SiteSections } from '@/lib/sections';
import { setSidebarCollapsed, useSidebarCollapsed } from '@/lib/sidebar-state';
import type { User } from '@/lib/types';
import type { UnreadCounts } from '@/lib/unread-counts';

interface Props {
  sections: SiteSections;
  user: User;
  unread: UnreadCounts;
  onLogout: () => void;
  /** The button with the avatar. */
  children: ReactElement;
}

/**
 * The panel of the cabinet over a page that has none of its own. It hangs from the right edge of the header (the
 * nearest positioned ancestor), not from the avatar: on a wide screen the avatar is far from the edge.
 */
export default function AccountPanel({ sections, user, unread, onLogout, children }: Props) {
  const pathname = usePathname();
  // The page it was opened on: any other page closes it, whatever has led there, and coming back does not reopen it.
  const [openOn, setOpenOn] = useState<string | null>(null);
  if (openOn !== null && openOn !== pathname) setOpenOn(null);
  const [startX, setStartX] = useState(0);
  const collapsed = useSidebarCollapsed();
  const edge = useRef<HTMLSpanElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  const onOpenChange = (open: boolean) => {
    if (open) setStartX(trigger.current!.getBoundingClientRect().right - edge.current!.getBoundingClientRect().right);
    setOpenOn(open ? pathname : null);
  };
  /** A link to the page that is already open changes no address. */
  const closeOnLink = (e: MouseEvent) => {
    if ((e.target as Element).closest('a')) setOpenOn(null);
  };
  /** Radix passes over links and would focus «Вийти», the first button: one more Enter would sign the person out. */
  const focusFirstLink = (e: Event) => {
    e.preventDefault();
    (e.currentTarget as HTMLElement).querySelector('a')?.focus({ preventScroll: true });
  };

  return (
    <Popover open={openOn === pathname} onOpenChange={onOpenChange}>
      <PopoverAnchor asChild><span ref={edge} aria-hidden="true" className="absolute inset-x-2 bottom-0" /></PopoverAnchor>
      <PopoverTrigger asChild ref={trigger}>{children}</PopoverTrigger>
      <PopoverContent align="end" avoidCollisions={false} aria-label={ACCOUNT_MENU_LABELS.dashboard} onClick={closeOnLink}
        onOpenAutoFocus={focusFirstLink} className="account-panel max-lg:hidden" style={{ '--start-x': `${startX}px` } as CSSProperties}>
        <CabinetNav sections={sections} user={user} unread={unread} onLogout={() => { setOpenOn(null); onLogout(); }}
          collapsed={collapsed} onToggle={() => setSidebarCollapsed(!collapsed)} />
      </PopoverContent>
    </Popover>
  );
}
