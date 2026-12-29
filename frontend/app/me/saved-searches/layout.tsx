import { C2CGate, c2cMetadata } from '@/components/c2c/gates';
import { isModuleEnabled } from '@/lib/site-settings';

// The C2C flag comes from the API: rendered on each request (otherwise "closed" would be baked in during
// build).
export const dynamic = 'force-dynamic';

export async function generateMetadata() {
  return (await isModuleEnabled('lots')) ? {} : c2cMetadata('social');
}

export default async function Layout({ children }: { children: React.ReactNode }) {
  // The page also holds lot subscriptions (11.10): with lots on it is open whatever the C2C mode.
  if (await isModuleEnabled('lots')) return children;
  return <C2CGate level="social">{children}</C2CGate>;
}
