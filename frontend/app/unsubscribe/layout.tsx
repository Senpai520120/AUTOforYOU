import type { Metadata } from 'next';

// Посилання з листа несе токен: не індексуємо, Referer не віддаємо (токен не має потрапити на сторонні сайти).
export const metadata: Metadata = {
  title: 'Відписка від листів',
  robots: { index: false, follow: false },
  referrer: 'no-referrer',
};

export default function UnsubscribeLayout({ children }: { children: React.ReactNode }) {
  return children;
}
