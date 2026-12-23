import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Зміна email',
  robots: { index: false },
};

export default function EmailChangeLayout({ children }: { children: React.ReactNode }) {
  return children;
}
