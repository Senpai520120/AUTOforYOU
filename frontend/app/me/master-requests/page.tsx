'use client';
import Link from 'next/link';
import { servicesApi } from '@/api/services';
import RequestList from '@/components/services/RequestList';
import ReplyForm from '@/components/services/ReplyForm';
import RequestSummary from '@/components/services/RequestSummary';
import { Button } from '@/components/shadcn/button';
import { useSiteConfig } from '@/lib/use-site-config';

export default function MasterRequestsPage() {
  const bookingEnabled = useSiteConfig()?.service_booking_enabled === true;
  return (
    <RequestList title="Заявки від клієнтів" emptyTitle="Заявок поки немає" fetchPage={servicesApi.incomingRequests}
      before={bookingEnabled ? () => (
        <p className="mb-4">
          <Link href="/me/master-requests/calendar" className="text-sm text-link underline">Календар запису</Link>
        </p>
      ) : undefined}
      render={(r, act) => (
        <>
          <RequestSummary request={r} />
          <p className="text-sm">
            {r.client_name}
            {r.contact_phone && <> · <a href={`tel:${r.contact_phone}`} className="text-link">{r.contact_phone}</a></>}
          </p>
          {(r.status === 'new' || r.status === 'accepted') && (
            <div className="flex flex-wrap gap-2">
              <Button type="button" size="sm"
                onClick={() => act(() => servicesApi.setRequestStatus(r.id, r.status === 'new' ? 'accepted' : 'done'))}>
                {r.status === 'new' ? 'Прийняти' : 'Виконано'}
              </Button>
              <Button type="button" size="sm" variant="outline"
                onClick={() => act(() => servicesApi.setRequestStatus(r.id, 'declined'))}>
                Відхилити
              </Button>
            </div>
          )}
          {r.review && (
            <div className="space-y-1 rounded-lg bg-secondary p-3 text-sm">
              <p className="font-medium">Відгук: ★ {r.review.score}</p>
              {r.review.text && <p className="whitespace-pre-line">{r.review.text}</p>}
              <ReplyForm initial={r.review.reply}
                onSubmit={reply => act(() => servicesApi.replyToReview(r.review!.id, reply))} />
            </div>
          )}
        </>
      )} />
  );
}
