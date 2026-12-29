'use client';
import { useState } from 'react';
import { servicesApi } from '@/api/services';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import { apiErrorText } from '@/lib/captcha';
import type { OfferPriceType } from '@/lib/services';
import NumberInput from '@/components/forms/NumberInput';

/** A master's answer: own price and a short text. The form opens on demand, so the feed stays short. */
export default function OfferForm({ requestId, onSent }: { requestId: number; onSent: () => void }) {
  const [open, setOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');

  if (!open) return <Button type="button" size="sm" onClick={() => setOpen(true)}>Відгукнутися</Button>;

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setSending(true);
    setError('');
    try {
      await servicesApi.createOffer(requestId, {
        price_uah: String(data.get('price_uah')),
        price_type: String(data.get('price_type')) as OfferPriceType,
        text: String(data.get('text') ?? '').trim(),
      });
      onSent();
    } catch (e) {
      setError(apiErrorText(e, 'Не вдалося надіслати відгук. Спробуйте ще раз.'));
      setSending(false);
    }
  };

  return (
    <form method="post" onSubmit={submit} className="space-y-3" data-testid="offer-form">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Ваша ціна, грн</span>
          <NumberInput plain name="price_uah" required integer min={1} max={99999999}
            className={FIELD_CLASS} />
        </label>
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Тип ціни</span>
          <select name="price_type" className={FIELD_CLASS}>
            <option value="from">Від</option>
            <option value="exact">Точна ціна</option>
          </select>
        </label>
      </div>
      <label className="block">
        <span className={FIELD_LABEL_CLASS}>Коментар клієнту</span>
        <textarea name="text" required maxLength={1000} rows={3} className={FIELD_CLASS} />
      </label>
      <p className="text-xs text-muted-foreground">Ціну бачить лише клієнт. Телефон і посилання не пишіть.</p>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <Button type="submit" size="sm" disabled={sending}>Надіслати відгук</Button>
    </form>
  );
}
