import { C2CGate, c2cMetadata } from '@/components/c2c/gates';

// The C2C flag comes from the API: rendered on each request (otherwise "closed" would be baked in during
// build).
export const dynamic = 'force-dynamic';

export async function generateMetadata() {
  return c2cMetadata('section');
}

export default async function Layout({ children }: { children: React.ReactNode }) {
  return <C2CGate level="section">{children}</C2CGate>;
}
