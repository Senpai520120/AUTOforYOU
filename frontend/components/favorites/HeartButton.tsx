'use client';
import { useState, useEffect, useRef } from 'react';
import { useAuth } from '@/lib/auth-context';
import { useSignedInAction } from '@/lib/use-signed-in-action';
import { getErrorMessage } from '@/lib/errors';
import { getFavoriteStatus, addFavorite, removeFavorite } from '@/api/favorites';
import { Heart } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

interface Props {
  listingType: 'local' | 'imported';
  listingId: number;
  size?: 'sm' | 'md';
}

export default function HeartButton({ listingType, listingId, size = 'md' }: Props) {
  const { user } = useAuth();
  const signedIn = useSignedInAction({ returnHere: true });
  const touchedKey = useRef(''); // the heart was clicked: a late status answer must not overwrite the result
  // Статус прив’язаний до (тип, id): при зміні оголошення або виході з акаунта
  // старе значення не показується (isFav = false), без setState в ефекті.
  const key = `${listingType}:${listingId}`;
  const [fav, setFav] = useState<{ key: string; value: boolean } | null>(null);
  const isFav = Boolean(user) && fav?.key === key && fav.value;
  const setIsFav = (value: boolean) => setFav({ key, value });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    getFavoriteStatus(listingType, listingId)
      .then(d => { if (!cancelled && touchedKey.current !== key) setFav({ key, value: d.is_favorite }); })
      .catch(() => {
        // Початковий статус не критичний: сердечко лишається незаповненим, дія покаже помилку.
      });
    return () => { cancelled = true; };
  }, [user, listingType, listingId, key]);

  const toggle = async () => {
    if (loading) return;
    touchedKey.current = key;
    setLoading(true);
    setError(null);
    try {
      if (isFav) {
        await removeFavorite(listingType, listingId);
        setIsFav(false);
      } else {
        await addFavorite(listingType, listingId);
        setIsFav(true);
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const label = isFav ? 'Прибрати з обраного' : 'Додати в обране';
  const sz = size === 'sm' ? 'size-4' : 'size-5';

  return (
    <span className="relative inline-flex">
    <button
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        signedIn(toggle);
      }}
      aria-label={label}
      aria-disabled={loading} // not disabled: that would drop the keyboard focus
      aria-pressed={isFav}
      className={`peer relative flex items-center justify-center rounded-full after:absolute after:left-1/2 after:top-1/2 after:size-11 after:-translate-x-1/2 after:-translate-y-1/2 after:content-[''] transition-colors focus-visible:ring-2 focus-visible:ring-ring ${
        size === 'sm' ? 'p-1' : 'p-2'
      } ${isFav ? 'text-destructive' : 'text-muted-foreground hover:text-destructive'}`}
    >
      <Heart className={sz} fill={isFav ? 'currentColor' : 'none'} strokeWidth={ICON_STROKE} aria-hidden="true" />
    </button>
    {/* For the mouse and the keyboard only; a screen reader has the same words as the name of the button. */}
    {!error && (
      <span aria-hidden="true" data-testid="heart-hint"
        className="pointer-events-none invisible absolute right-0 top-full z-20 mt-1 whitespace-nowrap rounded bg-foreground px-2 py-1 text-xs text-background shadow peer-hover:visible peer-focus-visible:visible">
        {label}
      </span>
    )}
    {error && (
      <span role="alert" className="absolute right-0 top-full mt-1 z-20 whitespace-nowrap rounded bg-destructive px-2 py-1 text-xs text-destructive-foreground shadow">
        {error}
      </span>
    )}
    </span>
  );
}
