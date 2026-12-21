/** «Показати ще» under a list from `usePaginatedList`; renders nothing on the last page. */
export default function LoadMore({ list }: {
  list: { hasNext: boolean; loadingMore: boolean; moreError: string | null; loadMore: () => Promise<void> };
}) {
  if (!list.hasNext) return null;
  return (
    <div className="mt-4 text-center">
      {list.moreError && <p role="alert" className="mb-2 text-sm text-destructive">{list.moreError}</p>}
      <button
        type="button"
        onClick={() => void list.loadMore()}
        disabled={list.loadingMore}
        className="min-h-11 px-6 rounded-md border border-border bg-card text-sm font-medium text-foreground hover:bg-secondary disabled:opacity-60"
      >
        {list.loadingMore ? 'Завантаження…' : 'Показати ще'}
      </button>
    </div>
  );
}
