'use client';
import { useState } from 'react';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import { MAX_WORK_CARDS, type NewWorkCard, type WorkCard } from '@/lib/services';
import WorkCards from './WorkCards';
import NumberInput from '@/components/forms/NumberInput';

const ACCEPT = 'image/jpeg,image/png,image/webp';

export default function WorkCardsEditor({ works, busy, onAdd, onDelete, onMove }: {
  works: WorkCard[];
  busy: boolean;
  onAdd: (work: NewWorkCard) => void;
  onDelete: (id: number) => void;
  onMove: (id: number, position: number) => void;
}) {
  const submit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    onAdd({
      before: data.get('before') as File,
      after: data.get('after') as File,
      text: String(data.get('text')).trim(),
      price_uah: String(data.get('price_uah')).trim(),
    });
  };
  const [removing, setRemoving] = useState<number | null>(null);
  // A new key empties the form only after the card has really appeared.
  const [formKey, setFormKey] = useState({ count: works.length, key: 0 });
  if (works.length !== formKey.count) {
    setFormKey({ count: works.length, key: formKey.key + 1 });
  }

  return (
    <section aria-labelledby="work-cards" className="space-y-3">
      <h2 id="work-cards" className="text-base font-medium text-foreground">Роботи «до/після»</h2>
      <WorkCards works={works} actions={(work, index) => (
        <div className="flex flex-wrap gap-2">
          {index > 0 && (
            <Button type="button" size="sm" variant="outline" disabled={busy}
              onClick={() => onMove(work.id, index - 1)}>Вище</Button>
          )}
          <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => setRemoving(work.id)}>
            Видалити
          </Button>
        </div>
      )} />
      <ConfirmDialog open={removing !== null} title="Видалити роботу?"
        message="Обидва фото й опис зникнуть з вашої сторінки. Відновити їх не можна."
        confirmLabel="Видалити роботу" onCancel={() => setRemoving(null)}
        onConfirm={() => { if (removing !== null) onDelete(removing); setRemoving(null); }} />
      {works.length < MAX_WORK_CARDS && (
        <form method="post" key={formKey.key} onSubmit={submit} className="space-y-2" data-testid="work-form">
          <label className="block">
            <span className={FIELD_LABEL_CLASS}>Фото «до»</span>
            <input name="before" type="file" accept={ACCEPT} required className="text-sm" />
          </label>
          <label className="block">
            <span className={FIELD_LABEL_CLASS}>Фото «після»</span>
            <input name="after" type="file" accept={ACCEPT} required className="text-sm" />
          </label>
          <label className="block">
            <span className={FIELD_LABEL_CLASS}>Що зроблено (без телефонів і посилань)</span>
            <textarea name="text" required maxLength={500} rows={3} className={FIELD_CLASS} />
          </label>
          <label className="block">
            <span className={FIELD_LABEL_CLASS}>Ціна, грн (необов’язково)</span>
            <NumberInput plain name="price_uah" integer min={1} max={99999999}
              className={FIELD_CLASS} />
          </label>
          <Button type="submit" size="sm" disabled={busy}>Додати роботу</Button>
        </form>
      )}
    </section>
  );
}
