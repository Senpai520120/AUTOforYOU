'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRequireAuth } from '@/lib/use-require-auth';
import { leadsApi } from '@/api/leads';
import { ACCOUNT_MENU_LABELS, leadStatusLabel } from '@/lib/labels';
import { formatDateTime, formatUah, formatUsd } from '@/lib/format';
import type { Lead, PaginatedResponse } from '@/lib/types';
import { useSiteConfig } from '@/lib/use-site-config';
import Spinner from '@/components/ui/Spinner';
import EmptyState from '@/components/ui/EmptyState';

export default function MyLeadsPage() {
  const { user, loading } = useRequireAuth();
  // Каталог лотів закритий флагом LOTS_ENABLED: без нього посилання на /listings веде на 404 (задача 10.29).
  const lotsOpen = useSiteConfig()?.lots_enabled === true;
  const [data, setData] = useState<PaginatedResponse<Lead> | null>(null);
  const [fetching, setFetching] = useState(true);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!user) return;
    let alive = true;
    leadsApi.mine()
      .then((d) => { if (alive) setData(d); })
      .catch(() => { if (alive) setFailed(true); })
      .finally(() => { if (alive) setFetching(false); });
    return () => { alive = false; };
  }, [user]);

  if (loading || !user || fetching) return <div className="flex justify-center py-20"><Spinner size="lg" /></div>;

  return (
    <div className="max-w-3xl mx-auto">
      <div className="flex items-center gap-3 mb-6">
        <Link href="/me" className="text-link hover:underline text-sm">← Кабінет</Link>
        <h1 className="text-xl font-medium text-foreground">{ACCOUNT_MENU_LABELS.leads}</h1>
      </div>

      {failed ? (
        <p role="alert" className="text-destructive bg-destructive/10 border border-destructive/40 rounded-xl p-4">
          Не вдалося завантажити заявки. Спробуйте оновити сторінку.
        </p>
      ) : !data || data.results.length === 0 ? (
        <EmptyState title="Заявок ще немає"
          hint="Заявка з'являється після розрахунку: порахуйте авто й натисніть «Залишити заявку»."
          action={{ label: 'Порахувати вартість', href: '/calculator' }} />
      ) : (
        <ul className="space-y-4">
          {data.results.map((lead) => (
            <li key={lead.id} data-testid="lead-item" className="bg-card border border-border rounded-xl p-5">
              <div className="flex justify-between items-start gap-3">
                <div>
                  <p className="font-mono font-medium text-foreground">{lead.public_id}</p>
                  <p className="text-xs text-muted-foreground">{formatDateTime(lead.created_at)}</p>
                  {lead.vehicle_label && <p className="text-sm text-foreground mt-1">{lead.vehicle_label}</p>}
                </div>
                <span className="text-xs bg-link/10 text-link px-2 py-1 rounded font-medium">
                  {leadStatusLabel(lead.status, lead.status_display)}
                </span>
              </div>
              {(lead.total_usd_full || lead.total_uah) && (
                <p className="font-medium text-foreground mt-2">
                  {lead.total_usd_full ? formatUsd(lead.total_usd_full) : ''}
                  {lead.total_usd_full && lead.total_uah ? ' / ' : ''}
                  {lead.total_uah ? formatUah(lead.total_uah) : ''}
                </p>
              )}
              {lotsOpen && lead.listing_id != null && (
                <Link href={`/listings/${lead.listing_id}`} className="text-sm text-link hover:underline mt-2 inline-block">
                  Переглянути лот →
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
