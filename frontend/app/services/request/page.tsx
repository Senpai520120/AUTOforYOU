'use client';
import OpenRequestForm from '@/components/services/OpenRequestForm';
import LoadingState from '@/components/ui/LoadingState';
import { useRequireAuth } from '@/lib/use-require-auth';

export default function OpenRequestPage() {
  const { user, loading } = useRequireAuth();
  if (loading || !user) return <LoadingState />;
  return (
    <div className="mx-auto max-w-2xl">
      <h1 className="mb-2 text-2xl font-medium text-foreground">Заявка для всіх майстрів</h1>
      <p className="mb-4 text-sm text-muted-foreground">
        До 5 майстрів запропонують свою ціну, ви оберете одного.
      </p>
      <OpenRequestForm />
    </div>
  );
}
