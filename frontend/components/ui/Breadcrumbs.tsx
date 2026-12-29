import Link from 'next/link';
import BackLink from '@/components/ui/BackLink';
import type { Crumb } from '@/lib/jsonld';

/**
 * Visible breadcrumbs (task 10.9). It accepts the same array {name, path} as breadcrumbLd,
 * so the HTML and the JSON-LD do not diverge. The last crumb is the current page: no link, aria-current.
 * The separator is decorative (aria-hidden).
 */
export default function Breadcrumbs({ crumbs }: { crumbs: Crumb[] }) {
  const items = crumbs.filter((c) => c.name);
  if (items.length === 0) return null;
  const parent = items.at(-2);
  return (
    <div className="flex flex-wrap items-center gap-x-4">
    {parent && <BackLink href={parent.path} />}
    <nav aria-label="Хлібні крихти" data-testid="breadcrumbs" className="text-sm text-muted-foreground">
      <ol className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {items.map((c, i) => {
          const last = i === items.length - 1;
          return (
            <li key={c.path} className="flex items-center gap-2" data-testid="breadcrumb">
              {i > 0 && <span aria-hidden="true" className="text-muted-foreground">›</span>}
              {last ? (
                <span aria-current="page" className="font-medium text-foreground">{c.name}</span>
              ) : (
                <Link href={c.path} className="text-link underline underline-offset-2 hover:text-link/80">
                  {c.name}
                </Link>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
    </div>
  );
}
