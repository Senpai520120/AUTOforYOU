'use client';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import type { NewReview } from '@/lib/services';

const CRITERIA = [['quality', 'Якість'], ['politeness', 'Ввічливість'], ['punctuality', 'Пунктуальність']] as const;

export default function ReviewForm({ onSubmit }: { onSubmit: (review: NewReview) => void }) {
  const submit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    onSubmit({
      quality: Number(data.get('quality')),
      politeness: Number(data.get('politeness')),
      punctuality: Number(data.get('punctuality')),
      text: String(data.get('text') ?? '').trim(),
    });
  };
  return (
    <form method="post" onSubmit={submit} className="space-y-2 border-t border-border pt-3" data-testid="review-form">
      <div className="grid gap-2 sm:grid-cols-3">
        {CRITERIA.map(([name, label]) => (
          <label key={name} className="block">
            <span className={FIELD_LABEL_CLASS}>{label}</span>
            <select name={name} required defaultValue="" className={FIELD_CLASS}>
              <option value="" disabled>Оцінка</option>
              {[5, 4, 3, 2, 1].map(n => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
        ))}
      </div>
      <label className="block">
        <span className={FIELD_LABEL_CLASS}>Відгук</span>
        <textarea name="text" rows={3} maxLength={2000} className={FIELD_CLASS} />
      </label>
      <Button type="submit" size="sm">Залишити відгук</Button>
    </form>
  );
}
