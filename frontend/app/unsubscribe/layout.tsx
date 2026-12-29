import type { Metadata } from 'next';

// The link from the email carries the token: do not index it, do not pass Referer (the token must not reach
// third-party sites).
export const metadata: Metadata = {
  title: 'Відписка від листів',
  robots: { index: false, follow: false },
  referrer: 'no-referrer',
};

export default function UnsubscribeLayout({ children }: { children: React.ReactNode }) {
  return children;
}
