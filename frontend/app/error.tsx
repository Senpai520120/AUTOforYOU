'use client';
import { useEffect } from 'react';
import { API_UNAVAILABLE_DIGEST } from '@/lib/api-unavailable';
import { useAutoRetry } from '@/lib/auto-retry';
import Link from 'next/link';
import { reportError } from '@/lib/reportError';
import { TriangleAlert } from 'lucide-react';

/** Kept outside the component: a retry that fails may draw it anew, and the pauses must go on growing. */
const backoff = { attempt: 0, at: 0 };
/** After such a silence it is another outage. */
const NEW_OUTAGE_AFTER_MS = 60_000;

export default function ErrorPage({
  error,
  retry,
}: {
  error: Error & { digest?: string };
  /** Asks the server again; `reset` would only draw the same failure anew. */
  retry: () => void;
}) {
  const updating = error.digest === API_UNAVAILABLE_DIGEST;
  useEffect(() => {
    // A restart of the backend is expected: reporting it from every open tab would flood the log.
    if (!updating) reportError(error);
  }, [error, updating]);

  useEffect(() => {
    if (updating && Date.now() - backoff.at > NEW_OUTAGE_AFTER_MS) backoff.attempt = 0;
  }, [updating]);
  useAutoRetry(updating, () => {
    backoff.attempt += 1;
    backoff.at = Date.now();
    retry();
  }, 0, backoff.attempt);

  return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] text-center px-4" data-testid="error-page">
      <TriangleAlert className="mx-auto mb-4 size-10 text-muted-foreground" strokeWidth={1.5} aria-hidden="true" />
      <h1 className="text-2xl font-medium text-foreground mb-2">
        {updating ? 'Сайт оновлюється, зачекайте хвилину' : 'Щось пішло не так'}
      </h1>
      <p className="text-muted-foreground mb-8 max-w-sm">
        {updating ? 'Сторінка відкриється сама, щойно сайт відповість.' : 'Сталася помилка при завантаженні сторінки. Спробуйте ще раз.'}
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
