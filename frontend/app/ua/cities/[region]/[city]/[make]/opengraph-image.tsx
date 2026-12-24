import { hubCard } from '@/lib/hub-og';
import { CATALOG_LABEL } from '@/lib/labels';
import { OG_CONTENT_TYPE, OG_SIZE } from '@/lib/og-card';

export const alt = `${CATALOG_LABEL} - AUTOforYOU`;
export const size = OG_SIZE;
export const contentType = OG_CONTENT_TYPE;
export const revalidate = 60;

export default async function Image({ params }: { params: Promise<{ region: string; city: string; make: string }> }) {
  return hubCard(await params);
}
