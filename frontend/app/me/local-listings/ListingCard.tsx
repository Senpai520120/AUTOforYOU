import Link from 'next/link';
import { TriangleAlert } from 'lucide-react';
import { formatDate, formatNumber } from '@/lib/format';
import type { LocalStatus } from '@/lib/types';
import ListingActions, { type ListingActionsProps } from './ListingActions';

const STATUS_BADGE: Record<LocalStatus, { label: string; cls: string }> = {
  active:   { label: 'Активне',         cls: 'bg-success/10 text-success' },
  pending:  { label: 'На модерації',    cls: 'bg-warning/15 text-foreground' },
  rejected: { label: 'Відхилено',       cls: 'bg-destructive/10 text-destructive' },
  hidden:   { label: 'Приховане',       cls: 'bg-muted text-muted-foreground' },
  sold:     { label: 'Продано',         cls: 'bg-link/10 text-link' },
  expired:  { label: 'Закінчилося',     cls: 'bg-muted text-muted-foreground' },
  blocked:  { label: 'Заблоковано',     cls: 'bg-destructive/10 text-destructive' },
  draft:    { label: 'Чернетка',        cls: 'bg-muted text-muted-foreground' },
  deleted:  { label: 'Видалено',        cls: 'bg-muted text-muted-foreground' },
};

function daysUntil(dateStr: string | null): number | null {
  if (!dateStr) return null;
  return Math.ceil((new Date(dateStr).getTime() - Date.now()) / 86400000);
}

/** One ad of the seller: what it is, what state it is in and what can be done with it. */
export default function ListingCard({ minPhotos, ...actions }: ListingActionsProps & { minPhotos: number }) {
  const l = actions.listing;
  const badge = STATUS_BADGE[l.status] ?? { label: l.status, cls: 'bg-muted text-muted-foreground' };
  const daysLeft = daysUntil(l.expires_at);
  const expiringSoon = l.status === 'active' && daysLeft !== null && daysLeft <= 3 && daysLeft >= 0;
  const isTop = l.promoted_until && new Date(l.promoted_until) > new Date();

  return (
    <div className={`bg-card border rounded-xl p-4 ${expiringSoon ? 'border-warning' : 'border-border'}`}>
      <div className="flex items-start justify-between gap-4">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            {/* A removed ad has no page any more */}
            {l.status === 'deleted' ? (
              <span className="font-medium text-foreground">{l.make} {l.model} {l.year}</span>
            ) : (
              <Link href={`/local/${l.id}`} className="font-medium text-foreground hover:text-link">
                {l.make} {l.model} {l.year}
              </Link>
            )}
            <span className={`text-xs px-2 py-0.5 rounded-sm font-medium ${badge.cls}`}>
              {badge.label}
            </span>
            {isTop && (
              <span className="text-xs px-2 py-0.5 rounded-sm font-medium bg-warning/15 text-foreground">
                ТОП
              </span>
            )}
          </div>
          <p className="text-sm text-muted-foreground mt-1">
            <span className="text-base font-medium text-foreground">{formatNumber(l.price)} {l.currency}</span>
            {' · '}{l.city_name}, {l.region_name}
            {' · '}{formatNumber(l.mileage_km)} км
          </p>

          {/* Validity period */}
          {l.expires_at && l.status === 'active' && daysLeft !== null && (
            <p className={`mt-1 flex items-center gap-1 text-xs ${expiringSoon ? 'text-foreground font-medium' : 'text-muted-foreground'}`}>
              {expiringSoon && <TriangleAlert className="size-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />}
              Дійсне до {formatDate(l.expires_at)}
              {daysLeft > 0 ? ` (${daysLeft} дн.)` : ' — закінчується сьогодні'}
            </p>
          )}
          {l.status === 'expired' && (
            <p className="mt-1 text-xs text-destructive">Термін дії закінчився. Продовжте оголошення безкоштовно.</p>
          )}

          {/* 4.3 (G1.3): blocked by a moderator — the reason; without «Показати знову» and «Продовжити» */}
          {l.status === 'blocked' && (
            <div data-testid="blocked-notice" className="mt-2 bg-destructive/10 border border-destructive/40 rounded-lg p-3 text-sm text-destructive">
              <strong>Заблоковано модератором.</strong>
              {l.blocked_reason ? <> Причина: {l.blocked_reason}</> : null}
            </div>
          )}

          {/* Rejection reason */}
          {l.status === 'rejected' && l.rejection_reason && (
            <div className="mt-2 bg-destructive/10 border border-destructive/40 rounded-lg p-3 text-sm text-destructive">
              <strong>Причина відхилення:</strong> {l.rejection_reason}
            </div>
          )}

          {l.status === 'pending' && (
            <p className="mt-2 text-xs text-foreground bg-warning/15 rounded px-2 py-1 inline-block">
              Очікує перевірки модератором
            </p>
          )}
          {minPhotos > 0 && (l.status === 'pending' || l.status === 'draft')
            && (l.photos_count ?? l.images.length) < minPhotos && (
            <p role="status" className="mt-2 text-xs text-foreground bg-warning/15 border border-warning rounded px-2 py-1">
              Додайте щонайменше {minPhotos} фото, щоб оголошення пройшло модерацію.{' '}
              <Link href={`/local/${l.id}/edit`} className="underline">Додати фото</Link>
            </p>
          )}
        </div>

        <span className="text-xs text-muted-foreground whitespace-nowrap">
          {formatDate(l.created_at)}
        </span>
      </div>

      {/* Actions */}
      <ListingActions {...actions} />
    </div>
  );
}
