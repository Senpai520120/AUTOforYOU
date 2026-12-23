'use client';
import { useState } from 'react';
import { Share2 } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { absoluteUrl } from '@/lib/site';
import { ICON_STROKE } from '@/lib/utils';

const LINK_CLASS = 'inline-flex min-h-11 items-center text-sm text-link underline underline-offset-4 hover:text-link/80';

/**
 * «Поділитися» (9.10): the system share sheet, a copied link where there is none, and Telegram/Viber links.
 * The address is built from the ad id, so nothing from the visitor's own URL or session gets shared.
 */
export default function ShareListing({ listingId, title }: { listingId: number; title: string }) {
  const [copied, setCopied] = useState(false);
  // Shown when the clipboard is unavailable (http) or refused: the visitor copies it by hand.
  const [shownUrl, setShownUrl] = useState('');
  const url = absoluteUrl(`/local/${listingId}`);

  const share = async () => {
    if (navigator.share) {
      try {
        await navigator.share({ title, url });
        return;
      } catch (e) {
        // the visitor closed the sheet: not an error, nothing to copy
        if ((e as Error).name === 'AbortError') return;
      }
    }
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setShownUrl(url);
    }
  };

  return (
    <div className="mt-3" data-testid="share-listing">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button type="button" variant="outline" onClick={share}>
          <Share2 strokeWidth={ICON_STROKE} aria-hidden="true" />
          Поділитися
        </Button>
        <a className={LINK_CLASS} target="_blank" rel="noopener noreferrer"
          href={`https://t.me/share/url?${new URLSearchParams({ url, text: title })}`}>
          Telegram
        </a>
        <a className={LINK_CLASS} href={`viber://forward?text=${encodeURIComponent(`${title} ${url}`)}`}>
          Viber
        </a>
      </div>
      {copied && <p role="status" className="mt-2 text-sm text-foreground">Посилання скопійовано.</p>}
      {shownUrl && (
        <Input readOnly aria-label="Посилання на оголошення" className="mt-2" value={shownUrl}
          onFocus={(e) => e.target.select()} />
      )}
    </div>
  );
}
