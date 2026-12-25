'use client';
import { useEffect } from 'react';
import Link from 'next/link';
import { reportError } from '@/lib/reportError';
import { TriangleAlert } from 'lucide-react';

export default function ErrorPage({
  error,
  retry,
}: {
  error: Error & { digest?: string };
  /** Asks the server again; `reset` would only draw the same failure anew. */
  retry: () => void;
}) {
  useEffect(() => {
    reportError(error);
  }, [error]);

  return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] text-center px-4" data-testid="error-page">
      <TriangleAlert className="mx-auto mb-4 size-10 text-muted-foreground" strokeWidth={1.5} aria-hidden="true" />
      <h1 className="text-2xl font-medium text-foreground mb-2">Щось пішло не так</h1>
      <p className="text-muted-foreground mb-8 max-w-sm">
        Сталася помилка при завантаженні сторінки. Спробуйте ще раз.
      </p>
      <div className="flex flex-wrap justify-center gap-3">
        <button
          onClick={retry}
          className="bg-primary hover:bg-primary/90 text-primary-foreground font-medium px-6 py-3 rounded-xl transition-colors"
        >
          Повторити
        </button>
        <Link
          href="/"
          className="border border-input hover:border-ring text-foreground font-medium px-6 py-3 rounded-xl transition-colors"
        >
          На головну
        </Link>
        <Link
          href="/calculator"
          className="border border-input hover:border-ring text-foreground font-medium px-6 py-3 rounded-xl transition-colors"
        >
          Калькулятор
        </Link>
      </div>
    </div>
  );
}
