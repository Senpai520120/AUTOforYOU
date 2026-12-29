/**
 * Server-side rendering errors of Next (SSR, route handlers) — into monitoring via the backend (task 7.6).
 * The same minimal report as from the browser: message, digest, path without query.
 */
import type { Instrumentation } from 'next';
import { buildReport } from './lib/reportError';
import { INTERNAL_API_URL, internalHeaders } from './lib/config.server';

export const onRequestError: Instrumentation.onRequestError = async (err, request) => {
  const api = INTERNAL_API_URL;
  const error = err as { message?: string; digest?: string };
  try {
    await fetch(`${api}/api/v1/monitoring/client-errors/`, {
      method: 'POST',
      body: JSON.stringify(buildReport(error, request.path, 'frontend-ssr')),
      headers: internalHeaders({ 'Content-Type': 'application/json' }),
      signal: AbortSignal.timeout(3000),
    });
  } catch {
    // monitoring unavailable — we do not break the error rendering
  }
};
