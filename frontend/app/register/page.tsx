import { firstParam, type SearchParamsRecord } from '@/lib/search-param';
import { getSignInHint } from '@/lib/sign-in-hint.server';
import RegisterForm from './RegisterForm';

export default async function RegisterPage({ searchParams }: { searchParams: Promise<SearchParamsRecord> }) {
  const [params, hint] = await Promise.all([searchParams, getSignInHint()]);
  return <RegisterForm nextParam={firstParam(params, 'next')} hint={hint} />;
}
