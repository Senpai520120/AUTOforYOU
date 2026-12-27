import Link from 'next/link';
import type { SiteSettings } from '@/lib/types';

/** 9.31: one message above every page; the text, link and last day are edited in the admin. */
export default function AnnouncementBar({ settings }: { settings: SiteSettings | null }) {
  const text = settings?.announcement_text;
  if (!text) return null;
  const url = settings.announcement_url;
  return (
    <aside aria-label="Оголошення сайту" className="border-b border-border bg-secondary text-center text-sm text-foreground">
      {url ? (
        <Link href={url} className="mx-auto flex min-h-11 max-w-7xl items-center justify-center px-4 py-2 font-medium underline underline-offset-4 hover:no-underline">
          {text}
        </Link>
      ) : (
        <p className="mx-auto max-w-7xl px-4 py-3">{text}</p>
      )}
    </aside>
  );
}
