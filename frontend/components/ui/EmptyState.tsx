import Link from 'next/link';
import type { ReactNode } from 'react';

interface Props {
  title: string;
  hint?: string;
  icon?: ReactNode;
  action?: { label: string; href?: string; onClick?: () => void };
  /** The page shows nothing else: the title is its heading. */
  isPage?: boolean;
}

/** Порожній стан: заголовок, підказка, необов'язкова дія. Помилку завантаження ним не показувати. */
export default function EmptyState({ title, hint, icon, action, isPage }: Props) {
  const Title = isPage ? 'h1' : 'p';
  const cls = 'mt-3 inline-flex min-h-11 items-center text-sm font-medium text-link underline underline-offset-4 hover:text-link/80';
  return (
    <div className="rounded-xl border border-dashed border-input bg-card p-10 text-center text-muted-foreground">
      {icon && <div className="mb-3 flex justify-center text-4xl" aria-hidden="true">{icon}</div>}
      <Title className="text-base font-medium text-foreground">{title}</Title>
      {hint && <p className="mt-1 text-sm">{hint}</p>}
      {action?.href && <Link href={action.href} className={cls}>{action.label}</Link>}
      {action && !action.href && <button type="button" onClick={action.onClick} className={cls}>{action.label}</button>}
    </div>
  );
}
