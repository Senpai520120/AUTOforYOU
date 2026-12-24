import { C2CGate, c2cMetadata } from '@/components/c2c/gates';
import { directMastersOpen, getSiteSettings } from '@/lib/site-settings';

// Прапорець C2C приходить з API: рендер на кожен запит (інакше під час збірки запечеться «закрито»).
export const dynamic = 'force-dynamic';

/** 9.71: діалоги з майстрами відкриті, навіть коли розділ оголошень чи подача закриті. */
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
