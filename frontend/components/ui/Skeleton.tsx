import { Skeleton as BaseSkeleton } from '@/components/shadcn/skeleton';

export default function Skeleton({ className = '' }: { className?: string }) {
  return <BaseSkeleton aria-hidden="true" className={`bg-border ${className}`} />;
}

/** Placeholder of a list of cards (header line, two text lines), announced like the spinner it replaces. */
export function ListSkeleton() {
  return (
    <div role="status" className="space-y-4">
      <span className="sr-only">Завантаження…</span>
      {Array.from({ length: 3 }).map((_, i) => (
        <div key={i} className="space-y-2 rounded-xl border bg-card p-5">
          <Skeleton className="h-5 w-1/3" />
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-4 w-1/2" />
        </div>
      ))}
    </div>
  );
}
