/**
 * Container healthcheck of the frontend (task 7.3): Next process liveness without calling the backend.
 * Public pages are deliberately not used: their rendering depends on the API.
 */
export const dynamic = 'force-dynamic';

export function GET() {
  return new Response('ok', { status: 200, headers: { 'Cache-Control': 'no-store' } });
}
