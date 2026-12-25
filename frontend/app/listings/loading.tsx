import { LOTS_LABEL } from '@/lib/labels';
import { ListingsGridSkeleton } from '@/components/ui/Skeleton';

export default function ListingsLoading() {
  return (
    <div>
      <h1 className="text-2xl font-medium text-foreground mb-6">{LOTS_LABEL}</h1>
      <div className="mt-6">
        <ListingsGridSkeleton />
      </div>
    </div>
  );
}
