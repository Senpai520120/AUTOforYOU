'use client';
import { useState } from 'react';
import { Bookmark } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { getErrorMessage } from '@/lib/errors';
import { useSignedInAction } from '@/lib/use-signed-in-action';
import { ICON_STROKE } from '@/lib/utils';
import { useSavedMasters } from './SavedMastersProvider';

/** Keeps a master in «Мої майстри»; a guest signs in and returns to this page. Needs SavedMastersProvider. */
export default function SaveMasterButton({ proId }: { proId: number }) {
  const masters = useSavedMasters();
  const signedIn = useSignedInAction({ returnHere: true });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const current = masters?.state(proId);

  // Nobody saves his own profile.
  if (!masters || current?.own) return null;
  const saved = current?.saved === true;

  const toggle = async () => {
    setBusy(true);
    setError('');
    try {
      await masters.toggle(proId);
    } catch (e) {
      setError(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <Button type="button" variant="outline" aria-pressed={saved} disabled={busy}
        onClick={() => signedIn(() => void toggle())}>
        <Bookmark className="size-4" fill={saved ? 'currentColor' : 'none'} strokeWidth={ICON_STROKE} aria-hidden="true" />
        {saved ? 'Збережено' : 'Зберегти'}
      </Button>
      {error && <p role="alert" className="mt-2 text-sm text-destructive">{error}</p>}
    </div>
  );
}
