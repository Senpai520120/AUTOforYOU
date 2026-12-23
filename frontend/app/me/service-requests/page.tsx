'use client';
import Link from 'next/link';
import { servicesApi } from '@/api/services';
import RequestList from '@/components/services/RequestList';
import RequestSummary from '@/components/services/RequestSummary';
import ReviewForm from '@/components/services/ReviewForm';
import { Button } from '@/components/shadcn/button';

export default function ServiceRequestsPage() {
  return (
    <RequestList title="Мої заявки майстрам" emptyTitle="Ви ще не залишали заявок" fetchPage={servicesApi.myRequests}
      render={(r, act) => (
        <>
          <RequestSummary request={r} />
          <p className="text-sm">
            {r.master_is_public
              ? <Link href={`/services/pro/${r.master}`} className="text-link underline">{r.master_name}</Link>
              : r.master_name}
          </p>
          {(r.status === 'new' || r.status === 'accepted') && (
            <Button type="button" size="sm" variant="outline" onClick={() => act(() => servicesApi.cancelRequest(r.id))}>
              Скасувати заявку
            </Button>
          )}
          {r.review && <p className="text-sm text-muted-foreground">Ваш відгук: ★ {r.review.score}</p>}
          {r.status === 'done' && !r.review && (
            <ReviewForm onSubmit={data => act(() => servicesApi.createReview(r.id, data))} />
          )}
        </>
      )} />
  );
}
