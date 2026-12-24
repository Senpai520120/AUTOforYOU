import { formatDate } from '@/lib/format';
import type { ProCardData } from '@/lib/services';

/** Jobs that clients have confirmed; nothing is shown before the first one. */
export default function JobsDone({ pro }: { pro: Pick<ProCardData, 'jobs_done_count' | 'last_job_done_on'> }) {
  if (!pro.jobs_done_count) return null;
  return (
    <span data-testid="jobs-done" className="text-foreground">
      Виконано робіт: {pro.jobs_done_count}
      {pro.last_job_done_on && <span className="text-muted-foreground"> · остання {formatDate(pro.last_job_done_on)}</span>}
    </span>
  );
}
