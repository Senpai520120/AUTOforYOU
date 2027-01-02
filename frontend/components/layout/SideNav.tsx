'use client';
import Link from 'next/link';
import { useId, type ReactElement, type ReactNode } from 'react';
import { PanelRightClose, PanelRightOpen, type LucideIcon } from 'lucide-react';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/shadcn/tooltip';
import CountBadge from '@/components/ui/CountBadge';
import { cn, ICON_STROKE } from '@/lib/utils';

export interface SideNavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  count?: number;
  /** What is counted, for screen readers. */
  countText?: string;
  /** Not a page of Next: a plain link. */
  external?: boolean;
}

export interface SideNavGroup {
  id: string;
  title?: string;
  items: SideNavItem[];
}

interface Props {
  /** The heading of the panel: a link to the page the sections belong to. */
  home: Pick<SideNavItem, 'href' | 'label' | 'icon'>;
  groups: SideNavGroup[];
  /** The items are not known yet: the panel keeps its place with quiet bars. */
  loading?: boolean;
  currentHref?: string;
  collapsed: boolean;
  /** Without it there is no button to fold. */
  onToggle?: () => void;
  footer?: ReactNode;
}

const ROW = 'relative flex min-h-11 w-full items-center gap-3 overflow-hidden rounded-full border border-transparent px-4 text-left text-sm font-medium whitespace-nowrap transition-colors motion-reduce:transition-none hover:bg-header-foreground/10 focus-visible:outline-2 focus-visible:outline-header-foreground aria-[current=page]:border-header-foreground/25 aria-[current=page]:bg-header-foreground/15';

/** Folded: clipped and transparent, but still there for the accessible name. */
const fading = (collapsed: boolean) =>
  cn('min-w-0 overflow-hidden whitespace-nowrap transition-opacity duration-200 motion-reduce:transition-none', collapsed && 'opacity-0');

/** The name in a tooltip, only when the panel hides it. */
function Tip({ label, show, className, children }: { label: string; show: boolean; className?: string; children: ReactElement }) {
  return (
    <Tooltip>
      {/* The wrapper is the trigger: Radix describes its trigger by the tooltip, and on the link itself the name
          would be read twice. Focus and hover reach the wrapper from inside. */}
      <TooltipTrigger asChild><span className={cn('flex', className)}>{children}</span></TooltipTrigger>
      {show && <TooltipContent side="left">{label}</TooltipContent>}
    </Tooltip>
  );
}

function RowContent({ icon: Icon, label, collapsed }: { icon: LucideIcon; label: string; collapsed: boolean }) {
  return (
    <>
      <Icon className="size-5 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
      <span className={fading(collapsed)}>{label}</span>
    </>
  );
}

export function SideNavButton({ icon, label, collapsed, onClick }: { icon: LucideIcon; label: string; collapsed: boolean; onClick: () => void }) {
  return (
    <Tip label={label} show={collapsed}>
      <button type="button" onClick={onClick} className={ROW}>
        <RowContent icon={icon} label={label} collapsed={collapsed} />
      </button>
    </Tip>
  );
}

function Row({ item, current, collapsed }: { item: SideNavItem; current: boolean; collapsed: boolean }) {
  const Anchor = item.external ? 'a' : Link;
  return (
    <Tip label={item.label} show={collapsed}>
      <Anchor href={item.href} aria-current={current ? 'page' : undefined} className={ROW}>
        <RowContent icon={item.icon} label={item.label} collapsed={collapsed} />
        {!!item.count && (
          <CountBadge count={item.count} text={item.countText} tone="accent" dot={collapsed}
            className={collapsed ? 'absolute top-2 right-3' : 'ml-auto'} />
        )}
      </Anchor>
    </Tip>
  );
}

function Group({ group, currentHref, collapsed }: { group: SideNavGroup; currentHref?: string; collapsed: boolean }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={group.title ? id : undefined} className={cn('py-1', collapsed && group.title && 'mt-1 border-t border-header-foreground/15 pt-2')}>
      {group.title && (
        <p id={id} className={collapsed ? 'sr-only' : 'px-4 pt-2 pb-1 text-xs uppercase tracking-wide whitespace-nowrap text-header-foreground/70'}>
          {group.title}
        </p>
      )}
      <ul className="space-y-0.5">
        {group.items.map(item => (
          <li key={item.href}><Row item={item} current={item.href === currentHref} collapsed={collapsed} /></li>
        ))}
      </ul>
    </div>
  );
}

/**
 * A dark side panel that folds to its icons. It knows nothing about what it lists. The height leaves room for the
 * page header and the announcement bar, so that the footer is on the screen before any scrolling.
 */
export default function SideNav({ home, groups, loading = false, currentHref, collapsed, onToggle, footer }: Props) {
  const toggleLabel = collapsed ? 'Розгорнути меню' : 'Згорнути меню';
  const HomeIcon = home.icon;
  const ToggleIcon = collapsed ? PanelRightOpen : PanelRightClose;
  return (
    <div data-on-dark data-testid="side-nav"
      className={cn(
        'flex max-h-[calc(100dvh-10rem)] flex-col rounded-3xl border border-header-foreground/15 bg-header text-header-foreground shadow-xl transition-[width] duration-200 motion-reduce:transition-none supports-[backdrop-filter]:bg-header/90 supports-[backdrop-filter]:backdrop-blur-md',
        collapsed ? 'w-18' : 'w-64',
      )}>
      <div className={cn('flex items-center gap-2 p-2', collapsed && 'flex-col')}>
        <Tip label={home.label} show={collapsed} className={collapsed ? undefined : 'min-w-0 flex-1'}>
          <Link href={home.href} aria-current={currentHref === home.href ? 'page' : undefined}
            className={cn(ROW, collapsed ? 'w-11 justify-center px-0' : 'pr-4 pl-1')}>
            <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-accent text-accent-foreground">
              <HomeIcon className="size-5" strokeWidth={ICON_STROKE} aria-hidden="true" />
            </span>
            <span className={collapsed ? 'sr-only' : 'truncate text-base'}>{home.label}</span>
          </Link>
        </Tip>
        {onToggle && (
          <Tip label={toggleLabel} show={collapsed}>
            <button type="button" onClick={onToggle} aria-label={toggleLabel}
              className="flex size-11 shrink-0 items-center justify-center rounded-full transition-colors motion-reduce:transition-none hover:bg-header-foreground/10 focus-visible:outline-2 focus-visible:outline-header-foreground">
              <ToggleIcon className="size-5" strokeWidth={ICON_STROKE} aria-hidden="true" />
            </button>
          </Tip>
        )}
      </div>
      <nav aria-label={home.label} aria-busy={loading || undefined}
        className={cn('min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-2 pb-2', collapsed ? '[scrollbar-width:none]' : '[scrollbar-color:var(--footer-muted)_transparent] [scrollbar-width:thin]')}>
        {loading
          ? [0, 1, 2, 3].map(i => <div key={i} aria-hidden="true" className="my-1 h-11 rounded-full bg-header-foreground/10" />)
          : groups.map(g => <Group key={g.id} group={g} currentHref={currentHref} collapsed={collapsed} />)}
      </nav>
      {footer && <div className="border-t border-header-foreground/10 p-2">{footer}</div>}
    </div>
  );
}
