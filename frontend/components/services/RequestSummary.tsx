import { formatDate } from '@/lib/format';
import { OUTCOME_LABELS, REQUEST_STATUS_LABELS, carLabel, type ClientServiceRequest, type IncomingServiceRequest } from '@/lib/services';

/** What both sides of a request see. */
export default function RequestSummary({ request }: { request: ClientServiceRequest | IncomingServiceRequest }) {
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium text-foreground">{request.category_name}</span>
        <span data-testid="request-status" className="rounded-sm bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground">
          {REQUEST_STATUS_LABELS[request.status]}
        </span>
      </div>
      <p className="text-xs text-muted-foreground">
        {[formatDate(request.created_at), carLabel(request),
          request.desired_date && `бажано ${formatDate(request.desired_date)}`].filter(Boolean).join(' · ')}
      </p>
      <p className="whitespace-pre-line text-sm text-foreground">{request.description}</p>
      {request.client_outcome && (
        <p data-testid="request-outcome" className="text-sm font-medium text-foreground">
          Клієнт повідомив: {OUTCOME_LABELS[request.client_outcome]}
        </p>
      )}
    </>
  );
}
