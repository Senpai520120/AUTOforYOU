'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { pricingApi } from '@/api/pricing';
import { Button } from '@/components/shadcn/button';
import { useAuth } from '@/lib/auth-context';
import { formatDateTime, formatUsd } from '@/lib/format';
import { CABINET_TEASER_LABELS as L } from '@/lib/labels';
import type { Calculation, User } from '@/lib/types';

/** The signed-in visitor's own latest calculation; the request goes from the browser, never into the cached page. */
function Continue({ user }: { user: User }) {
  const [last, setLast] = useState<{ owner: number; calculation: Calculation | null } | null>(null);
  useEffect(() => {
    let alive = true;
    pricingApi.myCalculations()
      .then(d => { if (alive) setLast({ owner: user.id, calculation: d.results[0] ?? null }); })
      .catch(() => {});
    return () => { alive = false; };
  }, [user.id]);
  // The id check keeps a previous account's figures off the screen after a re-login.
  const calculation = last?.owner === user.id ? last.calculation : null;

  return (
    <>
      <div>
        <h2 id="cabinet-teaser-heading" className="text-lg font-medium text-card-foreground">{L.continueHeading}</h2>
        {calculation && (
          <p className="mt-1 text-sm text-muted-foreground" data-testid="home-last-calculation">
            Останній розрахунок {formatDateTime(calculation.created_at)}:{' '}
            <span className="font-medium tabular-nums text-foreground">{formatUsd(calculation.breakdown?.total_usd_full ?? calculation.total_usd)}</span>, орієнтовно
          </p>
        )}
      </div>
      <Button asChild variant="outline">
        <Link href="/me/calculations">{L.continueAction}</Link>
      </Button>
    </>
  );
}

/** Why sign in (anonymous) or where to pick up (signed in), 13.19. */
export default function CabinetTeaser() {
  const { user, loading } = useAuth();
  // Who the visitor is is unknown until the session check ends: showing either text would flash.
  if (loading) return null;
  return (
    <section aria-labelledby="cabinet-teaser-heading" data-testid="home-cabinet-teaser"
      className="flex flex-col gap-4 rounded-xl border border-border bg-card p-6 md:flex-row md:items-center md:justify-between">
      {user ? <Continue user={user} /> : (
        <>
          <h2 id="cabinet-teaser-heading" className="text-lg font-medium text-card-foreground">{L.anonymousHeading}</h2>
          <Button asChild variant="outline">
            <Link href="/register">{L.anonymousAction}</Link>
          </Button>
        </>
      )}
    </section>
  );
}
