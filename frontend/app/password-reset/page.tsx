import { getSignInHint } from '@/lib/sign-in-hint.server';
import ResetRequestForm from './ResetRequestForm';

// The backend is unavailable during `npm run build`: the settings are read per request.
export const dynamic = 'force-dynamic';

export default async function PasswordResetRequestPage() {
  return <ResetRequestForm hint={await getSignInHint()} />;
}
