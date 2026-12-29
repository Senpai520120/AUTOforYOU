'use client';
import { useCallback, useEffect, useState } from 'react';
import { localApi } from '@/api/local';
import { getPaymentsConfig } from '@/api/payments';
import { ApiError } from '@/api/client';
import { PaymentsConfig, PromotionTariff } from '@/lib/types';
import { getErrorMessage } from '@/lib/errors';
import Modal from '@/components/ui/Modal';
import ErrorState from '@/components/ui/ErrorState';
import LoadingState from '@/components/ui/LoadingState';
import { ArrowUp, RefreshCw, Star, type LucideIcon } from 'lucide-react';
import { formatNumber } from '@/lib/format';

interface Props {
  listingId: number;
  listingTitle: string;
  defaultType?: 'renew' | 'bump' | 'top';
  onClose: () => void;
}

const TYPE_LABELS: Record<string, string> = {
  renew: 'Продовження',
  bump: 'Підняти',
  top: 'ТОП',
};

const TYPE_ICONS: Record<string, LucideIcon> = {
  renew: RefreshCw,
  bump: ArrowUp,
  top: Star,
};

/** Known 503 texts of promote; any other 5xx text stays hidden (6.2), only the generic message is shown. */
const PROMOTE_503_TEXTS = new Set(['Ціни ще не підтверджено', 'Оплата не налаштована', 'Оплата тимчасово недоступна']);

function promoteErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 503) {
    const detail = (err.data as { detail?: unknown } | null)?.detail;
    if (typeof detail === 'string' && PROMOTE_503_TEXTS.has(detail)) return detail;
    return 'Оплата тимчасово недоступна';
  }
  return getErrorMessage(err);
}

export default function PromoteModal({ listingId, listingTitle, defaultType, onClose }: Props) {
  const [tariffs, setTariffs] = useState<PromotionTariff[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [paying, setPaying] = useState(false);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState<unknown>(null);
  // null — the config is still loading; an error or 404 = payments disabled.
  const [config, setConfig] = useState<PaymentsConfig | null>(null);

  const loadTariffs = useCallback(() => {
    setLoading(true);
    setLoadError(null);
    void Promise.all([
      getPaymentsConfig().catch((): PaymentsConfig => ({ enabled: false, configured: false, sandbox: false })),
      localApi.tariffs(),
    ])
      .then(([cfg, data]) => {
        setConfig(cfg);
        setTariffs(data);
        const first = defaultType ? data.find(t => t.type === defaultType) : data[0];
        if (first) setSelected(first.code);
      })
      .catch(setLoadError)
      .finally(() => setLoading(false));
  }, [defaultType]);

  useEffect(() => {
    loadTariffs();
  }, [loadTariffs]);

  // «Back» from the payment page may restore this page as it was left, with the button still busy.
  useEffect(() => {
    const onShow = (event: PageTransitionEvent) => { if (event.persisted) setPaying(false); };
    window.addEventListener('pageshow', onShow);
    return () => window.removeEventListener('pageshow', onShow);
  }, []);

  async function handlePay() {
    if (!selected) return;
    setPaying(true);
    setError('');
    try {
      const checkout = await localApi.promote(listingId, selected);
      // Redirect to LiqPay hosted checkout page
      window.location.href = checkout.checkout_url;
    } catch (err: unknown) {
      setError(promoteErrorMessage(err));
      setPaying(false);
    }
  }

  const selectedTariff = tariffs.find(t => t.code === selected);
  const payable = config !== null && config.enabled && config.configured;

  return (
    <Modal title="Просування оголошення" onClose={onClose} showClose>
      <div>
        <div>
          <p className="text-sm text-muted-foreground mb-4 truncate">{listingTitle}</p>

          {/* Sandbox notice: only when the server says sandbox */}
          {config?.sandbox && (
            <div data-testid="sandbox-banner" className="bg-warning/15 border border-warning rounded-lg px-3 py-2 text-xs text-foreground mb-4">
              <strong>Тестовий режим (SANDBOX).</strong> Реальні гроші не списуються.
            </div>
          )}
          {config && !payable && (
            <p role="status" data-testid="payments-unavailable" className="bg-muted border border-border rounded-lg px-3 py-2 text-sm text-foreground mb-4">
              Оплата тимчасово недоступна
            </p>
          )}

          {loading ? (
            <LoadingState size="md" />
          ) : loadError ? (
            <div className="mb-4"><ErrorState error={loadError} onRetry={loadTariffs} /></div>
          ) : tariffs.length === 0 ? (
            <p data-testid="tariffs-empty" className="text-center text-sm text-muted-foreground py-6">
              Тарифів просування поки немає. Спробуйте пізніше.
            </p>
          ) : (
            <div className="space-y-2 mb-4">
              {tariffs.map(t => (
                <label
                  key={t.code}
                  className={`flex items-start gap-3 p-3 rounded-xl border cursor-pointer transition-colors ${
                    selected === t.code ? 'border-ring bg-link/10' : 'border-border hover:border-input'
                  }`}
                >
                  <input
                    type="radio"
                    name="tariff"
                    value={t.code}
                    checked={selected === t.code}
                    onChange={() => setSelected(t.code)}
                    className="mt-0.5"
                  />
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      {(() => { const Icon = TYPE_ICONS[t.type]; return Icon ? <Icon className="size-4 shrink-0 text-muted-foreground" strokeWidth={1.5} aria-hidden="true" /> : null; })()}
                      <span className="font-medium text-foreground text-sm">{t.name}</span>
                      <span className="ml-auto text-sm font-medium text-link whitespace-nowrap">
                        {formatNumber(t.price)} {t.currency}
                      </span>
                    </div>
                    {t.is_demo && (
                      <p className="text-[11px] text-foreground mt-0.5">Ціна орієнтовна</p>
                    )}
                    <p className="text-xs text-muted-foreground mt-0.5">{t.description}</p>
                    <span className="inline-block mt-1 text-[11px] bg-muted text-muted-foreground px-1.5 py-0.5 rounded">
                      {TYPE_LABELS[t.type]}
                      {t.duration_days > 0 ? ` · ${t.duration_days} дн.` : ''}
                    </span>
                  </div>
                </label>
              ))}
            </div>
          )}

          {error && <p role="alert" className="text-xs text-destructive mb-3">{error}</p>}

          <div className="flex gap-2">
            <button
              onClick={handlePay}
              disabled={!selected || paying || !payable}
              className="flex-1 bg-primary hover:bg-primary/90 disabled:opacity-50 text-primary-foreground font-medium py-2.5 rounded-xl text-sm transition-colors"
            >
              {paying ? 'Перехід до оплати...' : `Оплатити${selectedTariff ? ` ${formatNumber(selectedTariff.price)} ${selectedTariff.currency}` : ''}`}
            </button>
            <button
              onClick={onClose}
              className="px-4 border border-border rounded-xl text-sm text-muted-foreground hover:bg-muted transition-colors"
            >
              Скасувати
            </button>
          </div>
        </div>
      </div>
    </Modal>
  );
}
