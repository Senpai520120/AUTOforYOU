import Link from 'next/link';
import { localApi } from '@/api/local';
import type { LocalListing } from '@/lib/types';

/** A renewed ad may go to moderation instead of the catalog: its VIN is on another active ad by now. */
const renewedNotice = (l: LocalListing) =>
  l.status === 'pending'
    ? 'Оголошення передано на модерацію: авто з таким VIN уже є в каталозі.'
    : 'Оголошення продовжено.';

export interface ListingActionsProps {
  listing: LocalListing;
  /** Paid promotion: its buttons exist only when payments are on. */
  payments: boolean;
  busy: boolean;
  onRun: (l: LocalListing, action: () => Promise<LocalListing>, message: string | ((updated: LocalListing) => string)) => void;
  onSold: (l: LocalListing) => void;
  onPromote: (l: LocalListing, type: 'bump' | 'top') => void;
  onDelete: (l: LocalListing) => void;
}

export default function ListingActions({ listing: l, payments, busy, onRun, onSold, onPromote, onDelete }: ListingActionsProps) {
  return (
    <div className="mt-3 border-t border-border pt-3 flex gap-2 flex-wrap">
      {l.status === 'rejected' ? (
        <Link
          href={`/local/${l.id}/edit`}
          className="text-sm bg-primary hover:bg-primary text-primary-foreground px-3 py-1.5 rounded-lg transition-colors"
        >
          Редагувати і надіслати знову
        </Link>
      ) : (l.status === 'active' || l.status === 'pending' || l.status === 'hidden') ? (
        <Link
          href={`/local/${l.id}/edit`}
          className="text-sm border border-input hover:bg-muted text-foreground px-3 py-1.5 rounded-lg transition-colors"
        >
          Редагувати
        </Link>
      ) : l.status === 'draft' ? (
        <>
          <Link
            href={`/local/${l.id}/edit`}
            className="text-sm border border-input hover:bg-muted text-foreground px-3 py-1.5 rounded-lg transition-colors"
          >
            Редагувати та додати фото
          </Link>
          <button
            onClick={() => onRun(l, () => localApi.submitDraft(l.id), 'Оголошення надіслано на модерацію.')}
            disabled={busy}
            className="text-sm bg-primary hover:bg-primary/90 text-primary-foreground px-3 py-1.5 rounded-lg transition-colors disabled:opacity-60"
          >
            Надіслати на модерацію
          </button>
        </>
      ) : null}

      {l.status !== 'deleted' && (
        <Link
          href={`/me/local-listings/${l.id}/stats`}
          className="text-sm border border-input hover:bg-muted text-foreground px-3 py-1.5 rounded-lg transition-colors"
        >
          Статистика
        </Link>
      )}

      {/* 4.3 (Q9): renewal is free, one click; can_renew is computed by the backend */}
      {l.can_renew && (
        <button
          onClick={() => onRun(l, () => localApi.renew(l.id), renewedNotice)}
          disabled={busy}
          className="text-sm bg-success hover:bg-success text-success-foreground px-3 py-1.5 rounded-lg transition-colors disabled:opacity-60"
        >
          Продовжити безкоштовно
        </button>
      )}
      {l.status === 'hidden' && (
        <button
          onClick={() => onRun(l, () => localApi.setStatus(l.id, 'active'), 'Оголошення знову в каталозі.')}
          disabled={busy}
          className="text-sm border border-input hover:bg-muted text-foreground px-3 py-1.5 rounded-lg transition-colors disabled:opacity-60"
        >
          Показати знову
        </button>
      )}
      {l.status === 'active' && (
        <>
          <button
            onClick={() => onSold(l)}
            className="text-sm bg-success hover:bg-success text-success-foreground px-3 py-1.5 rounded-lg transition-colors"
          >
            Позначити проданим
          </button>
          <button
            onClick={() => onRun(l, () => localApi.setStatus(l.id, 'hidden'), 'Оголошення приховано з каталогу.')}
            disabled={busy}
            className="text-sm border border-input hover:bg-muted text-foreground px-3 py-1.5 rounded-lg transition-colors disabled:opacity-60"
          >
            Приховати
          </button>
          {payments && (
            <button
              onClick={() => onPromote(l, 'bump')}
              className="text-sm border border-link/40 hover:bg-link/10 text-link px-3 py-1.5 rounded-lg transition-colors"
            >
              ⬆️ Підняти
            </button>
          )}
          {payments && (
            <button
              onClick={() => onPromote(l, 'top')}
              className="text-sm border border-warning hover:bg-warning/15 text-foreground px-3 py-1.5 rounded-lg transition-colors"
            >
              ТОП
            </button>
          )}
        </>
      )}

      {(l.status !== 'sold' && l.status !== 'expired' && l.status !== 'blocked' && l.status !== 'deleted') && (
        <button
          onClick={() => onDelete(l)}
          className="text-sm border border-destructive/40 hover:bg-destructive/10 text-destructive px-3 py-1.5 rounded-lg transition-colors"
        >
          Видалити
        </button>
      )}
    </div>
  );
}
