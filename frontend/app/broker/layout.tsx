'use client';
import { useRequireAuth } from '@/lib/use-require-auth';
import Spinner from '@/components/ui/Spinner';

// Guest -> /login (useRequireAuth). The server decides who may see requests: pages show
// "Access restricted" on a 403 from the API, not based on the role field on the client.
export default function BrokerLayout({ children }: { children: React.ReactNode }) {
  const { user, loading } = useRequireAuth();
  if (loading || !user) return <div className="flex justify-center py-20"><Spinner size="lg" /></div>;
  return <div className="max-w-6xl mx-auto">{children}</div>;
}
