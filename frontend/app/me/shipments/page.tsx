'use client';
import { useEffect } from 'react';
import { useRequireAuth } from '@/lib/use-require-auth';
import { meApi } from '@/api/me';
import { formatDate } from '@/lib/format';
import { Shipment } from '@/lib/types';
import LoadMore from '@/components/ui/LoadMore';
import { usePaginatedList } from '@/lib/usePaginatedList';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import Badge from '@/components/ui/Badge';
import { useSiteConfig } from '@/lib/use-site-config';
import CabinetBackLink from '@/components/ui/CabinetBackLink';

const STATUS_STEPS = [
  'at_us_warehouse', 'loading', 'in_ocean',
  'at_eu_port', 'on_truck_to_ua', 'cleared', 'delivered',
];

const STATUS_LABELS: Record<string, string> = {
  at_us_warehouse: 'Склад США',
  loading: 'Завантаження',
  in_ocean: 'В морі',
  at_eu_port: 'Порт ЄС',
  on_truck_to_ua: 'Автовоз → UA',
  cleared: 'Розмитнено',
  delivered: 'Доставлено',
};

export default function MyShipmentsPage() {
  const { user, loading } = useRequireAuth();
  const siteConfig = useSiteConfig();
  const managerContact = siteConfig?.manager_contact ?? '';
  const list = usePaginatedList<Shipment>(meApi.shipments);
  const { items: shipments, busy, error, load } = list;

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  if (loading || !user || busy) return <LoadingState />;

  return (
    <div className="max-w-3xl mx-auto">
      <CabinetBackLink />
      <h1 className="text-2xl font-medium text-foreground mb-6">Мої контейнери</h1>

      {error ? (
        <ErrorState error={error} onRetry={load} />
      ) : shipments.length === 0 && !list.hasNext ? (
        <EmptyState
          title="Відстежуваних контейнерів немає"
          hint={managerContact
            ? `Зверніться до менеджера, щоб додати контейнер: ${managerContact}`
            : 'Зверніться до менеджера, щоб додати контейнер'}
          action={{ label: 'Контакти', href: '/contacts' }}
        />
      ) : (
        <div className="space-y-4">
          {shipments.map(s => {
            const step = STATUS_STEPS.indexOf(s.status);
            return (
              <div key={s.id} className="bg-card border border-border rounded-xl p-5">
                <div className="flex justify-between items-start mb-3">
                  <div>
                    <p className="font-medium text-foreground text-lg">{s.container_no}</p>
                    {s.vessel && <p className="text-sm text-muted-foreground">{s.vessel}</p>}
                  </div>
                  <div className="text-right">
                    <Badge variant={s.status === 'delivered' ? 'success' : 'info'}>
                      {STATUS_LABELS[s.status] ?? s.status}
                    </Badge>
                    {s.eta && <p className="text-xs text-muted-foreground mt-1">Орієнтовне прибуття: {formatDate(s.eta)}</p>}
                  </div>
                </div>
                {/* Progress bar */}
                <div className="flex gap-1 mt-3">
                  {STATUS_STEPS.map((st, i) => (
                    <div key={st} title={STATUS_LABELS[st]}
                      className={`flex-1 h-2 rounded-full transition-colors ${i <= step ? 'bg-primary' : 'bg-border'}`} />
                  ))}
                </div>
                <p className="text-xs text-muted-foreground mt-1">Крок {step + 1} з {STATUS_STEPS.length}: {STATUS_LABELS[s.status] ?? s.status_display}</p>
                <p className="text-xs text-muted-foreground mt-2">
                  {s.vehicle_count} авто · порт: {s.arrival_port_eu_display}
                </p>
              </div>
            );
          })}
        </div>
      )}
      {!error && <LoadMore list={list} />}
    </div>
  );
}
