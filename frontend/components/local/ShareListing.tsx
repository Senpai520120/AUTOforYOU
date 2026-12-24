'use client';
import { useState } from 'react';
import { Share2 } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from '@/components/shadcn/dropdown-menu';
import { Input } from '@/components/shadcn/input';
import { absoluteUrl } from '@/lib/site';
import { ICON_STROKE } from '@/lib/utils';

/**
 * «Поділитися» (9.10): one button. It opens the system share sheet; where there is none, a menu of its own
 * with Telegram, Viber and the link to copy.
 * The address is built from the ad id, so nothing from the visitor's own URL or session gets shared.
 */
export default function ShareListing({ listingId, title }: { listingId: number; title: string }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  // Shown when the clipboard is unavailable (http) or refused: the visitor copies it by hand.
  const [shownUrl, setShownUrl] = useState('');
  const url = absoluteUrl(`/local/${listingId}`);

  const openChange = async (next: boolean) => {
    if (!next || !navigator.share) { setOpen(next); return; }
    try {
      await navigator.share({ title, url });
    } catch (e) {
      // the visitor closed the sheet: not an error; anything else leaves the menu
      if ((e as Error).name !== 'AbortError') setOpen(true);
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setShownUrl(url);
    }
  };

  return (
    <div data-testid="share-listing">
      <DropdownMenu open={open} onOpenChange={openChange}>
        {/* The menu would open on the touch itself, and a browser opens the share sheet only on a finished tap. */}
        <DropdownMenuTrigger asChild>
          <Button type="button" variant="outline" onPointerDown={(e) => e.preventDefault()} onClick={() => openChange(!open)}>
            <Share2 strokeWidth={ICON_STROKE} aria-hidden="true" />
            Поділитися
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start">
          <DropdownMenuItem asChild className="min-h-11">
            <a target="_blank" rel="noopener noreferrer"
              href={`https://t.me/share/url?${new URLSearchParams({ url, text: title })}`}>
              Telegram
            </a>
          </DropdownMenuItem>
          <DropdownMenuItem asChild className="min-h-11">
            <a href={`viber://forward?text=${encodeURIComponent(`${title} ${url}`)}`}>Viber</a>
          </DropdownMenuItem>
          <DropdownMenuItem className="min-h-11" onSelect={copy}>Скопіювати посилання</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {copied && <p role="status" className="mt-2 text-sm text-foreground">Посилання скопійовано.</p>}
      {shownUrl && (
        <Input readOnly aria-label="Посилання на оголошення" className="mt-2" value={shownUrl}
          onFocus={(e) => e.target.select()} />
      )}
    </div>
  );
}
