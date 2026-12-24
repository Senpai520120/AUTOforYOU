'use client';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { hasSiteHistory } from '@/lib/nav-history';

/**
 * «← Назад»: real history when the visitor came from a page of the site (filters and scroll stay),
 * otherwise a link to the parent page.
 */
export default function BackLink({ href }: { href: string }) {
  const router = useRouter();
  const onClick = (e: React.MouseEvent) => {
    // A new tab or window has no history to return to: the parent page opens there.
    if (e.ctrlKey || e.metaKey || e.shiftKey || !hasSiteHistory()) return;
    e.preventDefault();
    router.back();
  };
  return (
    <Link href={href} onClick={onClick}
      className="inline-flex min-h-11 min-w-11 items-center gap-1 text-sm text-link hover:underline">
      <span aria-hidden="true">←</span> Назад
    </Link>
  );
}
