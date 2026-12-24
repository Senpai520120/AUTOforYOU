'use client';
import { useState } from 'react';
import { Phone } from 'lucide-react';
import { servicesApi } from '@/api/services';
import { Button } from '@/components/shadcn/button';
import { getErrorMessage } from '@/lib/errors';
import { useSignedInAction } from '@/lib/use-signed-in-action';
import { ICON_STROKE } from '@/lib/utils';

/** The phone is not in the page: it is requested on click, and only by a signed-in visitor. */
export default function MasterPhone({ proId }: { proId: number }) {
  const signedIn = useSignedInAction({ returnHere: true });
  const [phone, setPhone] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const reveal = async () => {
    setLoading(true);
    setError('');
    try {
      const { phone: number } = await servicesApi.phone(proId);
      if (number) setPhone(number);
      else setError('Майстер ще не підтвердив номер. Залиште заявку — він побачить її в кабінеті.');
    } catch (e) {
      setError(getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  };

  if (phone) {
    return <a href={`tel:${phone}`} data-testid="pro-phone" className="text-lg font-medium text-link">{phone}</a>;
  }
  return (
    <div>
      <Button type="button" variant="outline" disabled={loading} onClick={() => signedIn(() => void reveal())}>
        <Phone className="size-4" strokeWidth={ICON_STROKE} aria-hidden="true" />
        Показати телефон
      </Button>
      {error && <p role="alert" className="mt-2 text-sm text-destructive">{error}</p>}
    </div>
  );
}
