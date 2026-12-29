import { C2CGate, c2cMetadata } from '@/components/c2c/gates';
import { directMastersOpen, getSiteSettings } from '@/lib/site-settings';

// The C2C flag comes from the API: rendered on each request (otherwise "closed" would be baked in during
// build).
export const dynamic = 'force-dynamic';

/** 9.71: dialogs with masters are open even when the listings section or posting is closed. */
async function mastersOnly() {
  return directMastersOpen(await getSiteSettings(30));
}

export async function generateMetadata() {
  return (await mastersOnly()) ? {} : c2cMetadata('social');
}

export default async function Layout({ children }: { children: React.ReactNode }) {
  if (await mastersOnly()) return children;
  return <C2CGate level="social">{children}</C2CGate>;
}
