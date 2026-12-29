import { firstParam, type SearchParamsRecord } from '@/lib/search-param';
import ConfirmForm from './ConfirmForm';

export default async function PasswordResetConfirmPage({ searchParams }: { searchParams: Promise<SearchParamsRecord> }) {
  const params = await searchParams;
  return <ConfirmForm uid={firstParam(params, 'uid')} token={firstParam(params, 'token')} />;
}
