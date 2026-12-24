import HubPage, { hubMetadata } from '@/components/local/HubPage';
import type { SearchParams } from '@/lib/server-api';

// Дані з API: під час збірки backend недоступний. Запити самі кешуються на рівні fetch.
export const dynamic = 'force-dynamic';

type Props = { params: Promise<{ region: string; city: string; make: string }>; searchParams: Promise<SearchParams> };

export async function generateMetadata({ params }: Props) {
  return hubMetadata(await params);
}

export default async function Page({ params, searchParams }: Props) {
  return <HubPage params={await params} searchParams={await searchParams} />;
}
