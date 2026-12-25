'use client';
import Link from 'next/link';
import { servicesApi } from '@/api/services';
import ConfirmAction from '@/components/services/ConfirmAction';
import MyBookings from '@/components/services/MyBookings';
import MyOpenRequests from '@/components/services/MyOpenRequests';
import OutcomeButtons from '@/components/services/OutcomeButtons';
import RequestList from '@/components/services/RequestList';
import RequestSummary from '@/components/services/RequestSummary';
import ReviewForm from '@/components/services/ReviewForm';
import { useSiteConfig } from '@/lib/use-site-config';

export default function ServiceRequestsPage() {
  const config = useSiteConfig();
  const feedEnabled = config?.service_feed_enabled === true;
  const bookingEnabled = config?.service_booking_enabled === true;
  return (
    <RequestList title="Мої заявки майстрам" emptyTitle="Ви ще не залишали заявок" fetchPage={servicesApi.myRequests}
      before={reload => (
        <>
          {bookingEnabled && <MyBookings />}
          {feedEnabled && <MyOpenRequests onChosen={reload} />}
        </>
      )}
      render={(r, act) => (
        <>
          <RequestSummary request={r} />
          <p className="text-sm">
            {r.master_is_public
              ? <Link href={`/services/pro/${r.master}`} className="text-link underline">{r.master_name}</Link>
              : r.master_name}
          </p>
          {(r.status === 'new' || r.status === 'accepted') && (
            <ConfirmAction label="Скасувати заявку" title="Скасувати заявку?"
              message="Майстер побачить, що ви її скасували. Повернути заявку не можна."
              onConfirm={() => act(() => servicesApi.cancelRequest(r.id))} />
          )}
          {r.review && <p className="text-sm text-muted-foreground">Ваш відгук: ★ {r.review.score}</p>}
          {feedEnabled && <OutcomeButtons request={r} act={act} />}
          {r.can_review && !r.review && (
            <ReviewForm onSubmit={data => act(() => servicesApi.createReview(r.id, data))} />
          )}
        </>
      )} />
  );
}
