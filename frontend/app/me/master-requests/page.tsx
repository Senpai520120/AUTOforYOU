'use client';
import Link from 'next/link';
import { servicesApi } from '@/api/services';
import ConfirmAction from '@/components/services/ConfirmAction';
import RequestList from '@/components/services/RequestList';
import ReplyForm from '@/components/services/ReplyForm';
import RequestSummary from '@/components/services/RequestSummary';
import { Button } from '@/components/shadcn/button';
import { ACCOUNT_MENU_LABELS } from '@/lib/labels';
import { useIsPublishedMaster } from '@/lib/use-is-published-master';
import { useSiteConfig } from '@/lib/use-site-config';

export default function MasterRequestsPage() {
  const config = useSiteConfig();
  const published = useIsPublishedMaster(config?.service_booking_enabled === true);
  const links = [
    config?.service_feed_enabled && { href: '/me/master-requests/feed', label: ACCOUNT_MENU_LABELS.requestFeed },
    published && { href: '/me/master-requests/calendar', label: 'Календар запису' },
  ].filter(link => !!link);
  return (
    <RequestList title={ACCOUNT_MENU_LABELS.masterRequests} emptyTitle="Заявок поки немає" fetchPage={servicesApi.incomingRequests}
      before={links.length > 0 ? () => (
        <p className="mb-4 flex flex-wrap gap-x-4">
          {links.map(({ href, label }) => (
            <Link key={href} href={href} className="inline-flex min-h-11 items-center text-sm text-link underline">{label}</Link>
          ))}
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
              <ConfirmAction label="Відхилити" title="Відхилити заявку?"
                message="Клієнт отримає сповіщення. Повернути заявку не можна."
                onConfirm={() => act(() => servicesApi.setRequestStatus(r.id, 'declined'))} />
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
