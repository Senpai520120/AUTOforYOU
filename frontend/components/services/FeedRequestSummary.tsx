import { formatDate, formatDateTime, formatNumber } from '@/lib/format';
import { VISIT_LABELS, carLabel, type FeedItem, type MyOffer } from '@/lib/services';

/** What the client wrote, as both the client and the masters see it. No name and no phone by design. */
export default function FeedRequestSummary({ request }: { request: FeedItem | MyOffer['request'] }) {
  return (
    <>
      <p className="text-xs text-muted-foreground">
        {[formatDate(request.created_at), request.city_name, carLabel(request),
          request.status === 'open' && `діє до ${formatDateTime(request.expires_at)}`].filter(Boolean).join(' · ')}
      </p>
      <p className="whitespace-pre-line break-words text-sm text-foreground">{request.description}</p>
      <p className="text-sm text-muted-foreground">
        {VISIT_LABELS[request.visit]}
        {request.budget_uah && ` · орієнтовно ${formatNumber(request.budget_uah)} грн`}
      </p>
    </>
  );
}
