import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';
import type { Listing } from './types';

/** The single line thickness of lucide icons across the whole site. */
export const ICON_STROKE = 1.5;

/** Gluing Tailwind classes together without conflicts (shadcn). */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Generates a human-readable slug for a listing URL.
 * Format: {id}-{make}-{model}-{year}  e.g. "42-toyota-camry-2020"
 * parseInt(slug) always recovers the id for backend fetch.
 */
export function listingSlug(listing: Listing): string {
  const v = listing.vehicle_detail;
  const readable = `${v.make}-${v.model}-${v.year}`
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');
  return `${listing.id}-${readable}`;
}
