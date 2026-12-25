'use client';
import OpenRequestForm from '@/components/services/OpenRequestForm';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import LoadingState from '@/components/ui/LoadingState';
import { HOME_LABEL, SERVICES_LABEL } from '@/lib/labels';
import { useRequireAuth } from '@/lib/use-require-auth';

export default function OpenRequestPage() {
  const { user, loading } = useRequireAuth();
  if (loading || !user) return <LoadingState />;
  return (
    <div className="mx-auto max-w-2xl">
      <Breadcrumbs crumbs={[
        { name: HOME_LABEL, path: '/' }, { name: SERVICES_LABEL, path: '/services' }, { name: 'Заявка для всіх майстрів', path: '/services/request' },
      ]} />
      <h1 className="mb-2 mt-4 text-2xl font-medium text-foreground">Заявка для всіх майстрів</h1>
      <p className="mb-4 text-sm text-muted-foreground">
        Майстри запропонують свою ціну, ви оберете одного.
      </p>
      <OpenRequestForm />
    </div>
  );
}
