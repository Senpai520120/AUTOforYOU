'use client';
import { useSiteConfig } from '@/lib/use-site-config';
import PartnerVinLink from '@/components/calculator/PartnerVinLink';

const MAX_TIPS = 10;

export function parseCheckTips(raw: string | undefined | null): string[] {
  return (raw ?? '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean).slice(0, MAX_TIPS);
}

/**
 * Tips «Як перевірити авто перед купівлею» (task 10.29) on the listing card.
 * The text is written by the owner in the admin (SiteSettings.listing_check_tips); it is not in the code.
 * Empty or API unavailable — no block.
 * A place for a VIN check: partner link from settings (PartnerVinLink); while the URL is not set —
 * nothing is shown. The frozen /vin-check section is not opened.
 */
export default function ListingCheckTips() {
  const config = useSiteConfig();
  const tips = parseCheckTips(config?.listing_check_tips);
  return (
    <>
      {tips.length > 0 && (
    <section data-testid="listing-check-tips" aria-labelledby="check-tips-title" className="mt-8">
      <h2 id="check-tips-title" className="text-lg font-medium text-foreground mb-3">Як перевірити авто перед купівлею</h2>
      <ul className="bg-card border rounded-xl p-4 text-sm text-foreground list-disc pl-8 space-y-1">
        {tips.map((t, i) => <li key={i}>{t}</li>)}
      </ul>
    </section>
      )}
      <PartnerVinLink />
    </>
  );
}
