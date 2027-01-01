'use client';
import { useState } from 'react';
import Image from 'next/image';
import { UserRound } from 'lucide-react';
import { avatarColour, avatarInitial } from '@/lib/avatar';
import { cn, ICON_STROKE } from '@/lib/utils';

interface Props {
  /** The public name: gives the letter and the colour. Never an email. */
  name: string;
  url?: string | null;
  /** Side of the circle in CSS pixels: fixed, so nothing jumps when the photo arrives. */
  size: number;
  /** Leave empty when the name stands next to the circle. */
  alt?: string;
  /** The header is on screen at once; elsewhere the photo loads lazily. */
  eager?: boolean;
  className?: string;
}

/**
 * The profile photo in a circle; without one — the first letter of the name on the person's colour.
 * A changed photo fades in over the previous one.
 */
export default function Avatar({ name, url, size, alt = '', eager = false, className }: Props) {
  const [{ current, previous }, setPhotos] = useState({ current: url, previous: url });
  // Adjusted while rendering: the old photo must stay under the new one from the first frame.
  if (url !== current) setPhotos({ current: url, previous: current });
  const changed = current !== previous;
  const initial = avatarInitial(name);

  const photo = (src: string, extra = '') => (
    // Already a small square of ours: the optimizer has nothing to add.
    <Image key={src} src={src} alt="" width={size} height={size} unoptimized
      loading={eager ? 'eager' : 'lazy'} className={cn('absolute inset-0 size-full object-cover', extra)} />
  );

  return (
    <span
      data-testid="avatar"
      {...(alt ? { role: 'img', 'aria-label': alt } : { 'aria-hidden': true })}
      className={cn('relative inline-flex shrink-0 select-none items-center justify-center overflow-hidden rounded-full font-medium leading-none text-avatar-foreground', className)}
      style={{ width: size, height: size, fontSize: size * 0.45, backgroundColor: `var(--avatar-${avatarColour(name)})` }}
    >
      {initial || <UserRound style={{ width: size * 0.55, height: size * 0.55 }} strokeWidth={ICON_STROKE} />}
      {current && changed && previous && photo(previous)}
      {current && photo(current, changed ? 'motion-safe:animate-in motion-safe:fade-in motion-safe:duration-500' : '')}
    </span>
  );
}
