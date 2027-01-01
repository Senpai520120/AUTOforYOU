import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Email акаунту',
  robots: { index: false },
};

export default function EmailChangeLayout({ children }: { children: React.ReactNode }) {
  return children;
}
