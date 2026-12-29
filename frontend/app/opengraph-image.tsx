import { brandCard, OG_CONTENT_TYPE, OG_SIZE } from '@/lib/og-card';

// Default brand image: covers all segments without their own (/listings, /ua, legal pages...). No rate
// figures.
export const alt = 'AUTOforYOU - авто з США під ключ';
export const size = OG_SIZE;
export const contentType = OG_CONTENT_TYPE;

export default async function Image() {
  return brandCard();
}
