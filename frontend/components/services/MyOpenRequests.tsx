'use client';
import Link from 'next/link';
import { useCallback, useEffect, useId, useState } from 'react';
import { servicesApi } from '@/api/services';
import PhoneInput from '@/components/forms/PhoneInput';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import ErrorState from '@/components/ui/ErrorState';
import LoadMore from '@/components/ui/LoadMore';
import LoadingState from '@/components/ui/LoadingState';
import Modal from '@/components/ui/Modal';
import { useAuth } from '@/lib/auth-context';
import { apiErrorText } from '@/lib/captcha';
import { pluralUk } from '@/lib/plural';
import {
  FEED_STATUS_LABELS, LIFETIME_DAYS, OFFER_SORTS, daysLabel, offerPriceLabel, type ClientOffer, type MyOpenRequest,
  type OfferSort,
} from '@/lib/services';
import { useSiteConfig } from '@/lib/use-site-config';
import { useSingleFlight } from '@/lib/use-single-flight';
import { usePaginatedList } from '@/lib/usePaginatedList';
import FeedRequestSummary from './FeedRequestSummary';
import JobsDone from './JobsDone';
import RequestPhotoEditor, { PhotoStrip } from './RequestPhotos';
import VerifiedMark from './VerifiedMark';

const FAILED = 'Не вдалося виконати дію. Спробуйте ще раз.';

/** The client's requests to all masters with the offers on them. `onChosen`: a new direct request exists. */
export default function MyOpenRequests({ onChosen }: { onChosen: () => void }) {
  const list = usePaginatedList<MyOpenRequest>(servicesApi.myOpenRequests);
  const { items, busy, error, load, refresh } = list;
  // Without a spinner: what is started in another request stays.
  const reload = () => refresh().catch(load);

  useEffect(() => { load(); }, [load]);

  return (
    <section aria-labelledby="open-requests" className="mb-8">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="open-requests" className="text-lg font-medium text-foreground">Заявки для всіх майстрів</h2>
        <Button asChild size="sm"><Link href="/services/request">Опублікувати заявку для всіх майстрів</Link></Button>
      </div>
      {busy ? <LoadingState />
        : error ? <ErrorState error={error} onRetry={load} />
        : (
          <ul className="space-y-3">
            {items.map(item => (
              <OpenRequestCard key={item.id} request={item} reload={reload}
                onChosen={() => { void reload(); onChosen(); }} />
            ))}
          </ul>
        )}
      {!busy && !error && <LoadMore list={list} />}
      <h2 className="mt-8 text-lg font-medium text-foreground">Заявки конкретним майстрам</h2>
    </section>
  );
}

function OpenRequestCard({ request, reload, onChosen }: {
  request: MyOpenRequest;
  reload: () => Promise<void>;
  onChosen: () => void;
}) {
  const photosEnabled = useSiteConfig()?.service_feed_photos_enabled === true;
  const [days, setDays] = useState<number>(LIFETIME_DAYS[0]);
  const [closing, setClosing] = useState(false);
  const [error, setError] = useState('');
  const once = useSingleFlight();
  const open = request.status === 'open';

  const act = (action: () => Promise<unknown>) => once(async () => {
    setError('');
    try {
      await action();
    } catch (e) {
      setError(apiErrorText(e, FAILED));
      return;
    }
    await reload();
  });

  return (
    <li data-testid="open-request" className="space-y-2 rounded-xl border border-border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium text-foreground">{request.category_name}</span>
        <span className="rounded-sm bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground">
          {FEED_STATUS_LABELS[request.status]}
        </span>
      </div>
      <FeedRequestSummary request={request} />
      {open && photosEnabled && !request.is_hidden
        ? <RequestPhotoEditor requestId={request.id} photos={request.photos} onChange={reload} />
        : <PhotoStrip photos={request.photos} />}
      {request.is_hidden && (
        <p className="text-sm text-destructive">Модератор приховав заявку зі стрічки. Майстри її не бачать.</p>
      )}
      {open && (
        <>
          <p className="text-sm text-foreground">Відгуків: {request.offers_count}</p>
          {request.offers_count > 0 && (
            <Offers requestId={request.id} count={request.offers_count} onChosen={onChosen} />
          )}
          <div className="flex flex-wrap items-end gap-2">
            {request.can_extend && (
              <>
                <label className="block">
                  <span className={FIELD_LABEL_CLASS}>Продовжити на</span>
                  <select value={days} onChange={e => setDays(Number(e.target.value))} className={FIELD_CLASS}>
                    {LIFETIME_DAYS.map(d => <option key={d} value={d}>{daysLabel(d)}</option>)}
                  </select>
                </label>
                <Button type="button" variant="outline"
                  onClick={() => act(() => servicesApi.extendOpenRequest(request.id, days))}>
                  Продовжити
                </Button>
              </>
            )}
            <Button type="button" variant="outline" onClick={() => setClosing(true)}>Закрити заявку</Button>
          </div>
        </>
      )}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <ConfirmDialog open={closing} title="Закрити заявку?" message="Вона зникне зі стрічки майстрів."
        confirmLabel="Закрити" onCancel={() => setClosing(false)}
        onConfirm={() => { setClosing(false); void act(() => servicesApi.closeOpenRequest(request.id)); }} />
    </li>
  );
}

function Offers({ requestId, count, onChosen }: { requestId: number; count: number; onChosen: () => void }) {
  const [sort, setSort] = useState<OfferSort>('recommended');
  const [picked, setPicked] = useState<ClientOffer | null>(null);
  const fetchPage = useCallback(
    (page: number) => servicesApi.openRequestOffers(requestId, sort, page), [requestId, sort]);
  const list = usePaginatedList<ClientOffer>(fetchPage);
  const { items, busy, error, load } = list;

  useEffect(() => { load(); }, [load, count]);

  return (
    <>
      {count > 1 && (
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Сортувати відгуки</span>
          <select value={sort} onChange={e => setSort(e.target.value as OfferSort)} className={FIELD_CLASS}>
            {OFFER_SORTS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
      )}
      {busy ? <LoadingState /> : error ? <ErrorState error={error} onRetry={load} /> : (
      <ul className="space-y-2">
        {items.map(offer => (
          <li key={offer.id} data-testid="offer" className="space-y-1 rounded-lg bg-secondary p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Link href={`/services/pro/${offer.master.id}`} className="font-medium text-link underline">
                {offer.master.display_name}
              </Link>
              {offer.master.is_verified && <VerifiedMark />}
              <span>{ratingLabel(offer.master)}</span>
            </div>
            <p><JobsDone pro={offer.master} /></p>
            <p className="font-medium text-foreground">{offerPriceLabel(offer)}</p>
            <p className="whitespace-pre-line break-words text-foreground">{offer.text}</p>
            <Button type="button" size="sm" onClick={() => setPicked(offer)}>Обрати майстра</Button>
          </li>
        ))}
      </ul>
      )}
      {!busy && !error && <LoadMore list={list} />}
      {picked && (
        <ChooseDialog requestId={requestId} offer={picked} onClose={() => setPicked(null)} onChosen={onChosen} />
      )}
    </>
  );
}

function ratingLabel({ rating_avg, rating_count }: ClientOffer['master']): string {
  if (!rating_count) return 'Відгуків про майстра ще немає';
  const reviews = pluralUk(rating_count, { one: 'відгук', few: 'відгуки', many: 'відгуків' });
  return `★ ${rating_avg} · ${rating_count} ${reviews}`;
}

/** Choosing a master hands him the phone, so the client sees the number and agrees to it here. */
function ChooseDialog({ requestId, offer, onClose, onChosen }: {
  requestId: number;
  offer: ClientOffer;
  onClose: () => void;
  onChosen: () => void;
}) {
  const { user } = useAuth();
  const phoneId = useId();
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const phone = String(new FormData(event.currentTarget).get('contact_phone') ?? '').trim();
    setSending(true);
    setError('');
    try {
      await servicesApi.chooseOffer(requestId, offer.id, phone);
      onClose();
      onChosen();
    } catch (e) {
      setError(apiErrorText(e, FAILED));
      setSending(false);
    }
  };

  return (
    <Modal title={`Обрати: ${offer.master.display_name}`} onClose={onClose}>
      <form method="post" onSubmit={submit} className="space-y-3">
        <div>
          <label htmlFor={phoneId} className={FIELD_LABEL_CLASS}>Ваш телефон</label>
          <PhoneInput id={phoneId} name="contact_phone" required autoFocus defaultValue={user?.phone ?? ''} />
        </div>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" required className="mt-0.5 size-4" />
          <span>Погоджуюсь передати мій телефон цьому майстру, щоб він зв’язався зі мною</span>
        </label>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <div className="flex justify-end gap-3">
          <Button type="button" variant="outline" onClick={onClose}>Скасувати</Button>
          <Button type="submit" disabled={sending}>Підтвердити вибір</Button>
        </div>
      </form>
    </Modal>
  );
}
