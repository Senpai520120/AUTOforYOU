'use client';
import { useState } from 'react';
import { useRequireAuth } from '@/lib/use-require-auth';
import LoadingState from '@/components/ui/LoadingState';
import LocalListingForm from '@/components/local/LocalListingForm';
import { Button } from '@/components/shadcn/button';
import { clearListingDraft, readListingDraft } from '@/lib/listing-draft';
import { formatDate } from '@/lib/format';

/** 9.12: with a saved draft the seller chooses first, so the empty form never overwrites it. */
function NewListing({ userId }: { userId: number }) {
  const [draft] = useState(() => readListingDraft(userId));
  const [choice, setChoice] = useState<'resume' | 'fresh' | null>(draft ? null : 'fresh');

  if (draft && !choice) {
    return (
      <div data-testid="draft-choice" className="bg-muted border border-border rounded-2xl p-6">
        <p className="font-medium text-foreground mb-1">У вас є незавершене оголошення</p>
        <p className="text-sm text-muted-foreground mb-4">
          {[draft.fields.make, draft.fields.model, draft.fields.year].filter(Boolean).join(' ')}
          {' '}Збережено {formatDate(new Date(draft.savedAt).toISOString())}. Фото не зберігаються, додайте їх знову.
        </p>
        <div className="flex flex-wrap gap-3">
          <Button type="button" onClick={() => setChoice('resume')}>Продовжити чернетку</Button>
          <Button type="button" variant="outline" onClick={() => { clearListingDraft(userId); setChoice('fresh'); }}>
            Почати заново
          </Button>
        </div>
      </div>
    );
  }
  return <LocalListingForm initial={choice === 'resume' ? draft?.fields : undefined} />;
}

export default function NewLocalListingPage() {
  const { user, loading } = useRequireAuth();

  if (loading || !user) return <LoadingState />;

  return (
    <div className="max-w-2xl mx-auto">
      <h1 className="text-2xl font-medium text-foreground mb-2">Подати оголошення</h1>
      <p className="text-sm text-muted-foreground mb-8">Розмістіть авто в розділі «Авто в Україні» — безкоштовно</p>
      <NewListing key={user.id} userId={user.id} />
    </div>
  );
}
