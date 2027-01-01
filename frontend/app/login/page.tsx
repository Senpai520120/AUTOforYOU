import { firstParam, type SearchParamsRecord } from '@/lib/search-param';
import { getSignInHint } from '@/lib/sign-in-hint.server';
import LoginForm from './LoginForm';

export default async function LoginPage({ searchParams }: { searchParams: Promise<SearchParamsRecord> }) {
  const [params, hint] = await Promise.all([searchParams, getSignInHint()]);
  const query = {
    next: firstParam(params, 'next'),
    ssoError: firstParam(params, 'sso_error'),
    authError: firstParam(params, 'auth_error'),
    provider: firstParam(params, 'provider'),
    deletion: firstParam(params, 'deletion'),
  };
  return <LoginForm query={query} hint={hint} />;
}
