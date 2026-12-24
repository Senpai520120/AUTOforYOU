'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { servicesApi } from '@/api/services';
import { ApiError } from '@/api/client';
import CityPicker from '@/components/services/CityPicker';
import FeedRequestSummary from '@/components/services/FeedRequestSummary';
import OfferForm from '@/components/services/OfferForm';
import { PhotoStrip } from '@/components/services/RequestPhotos';
import ReportRequest from '@/components/services/ReportRequest';
import { Button } from '@/components/shadcn/button';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import LoadMore from '@/components/ui/LoadMore';
import LoadingState from '@/components/ui/LoadingState';
import { apiErrorText } from '@/lib/captcha';
import {
  MAX_OFFERS, OFFER_STATUS_LABELS, offerPriceLabel, type FeedItem, type FeedSettings, type MyOffer, type OwnOffer,
} from '@/lib/services';
import { useRequireAuth } from '@/lib/use-require-auth';
import { usePaginatedList } from '@/lib/usePaginatedList';

const CARD_CLASS = 'space-y-2 rounded-xl border border-border bg-card p-4';

export default function RequestFeedPage() {
  const { user, loading } = useRequireAuth();
  const [settings, setSettings] = useState<FeedSettings | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [tab, setTab] = useState<'feed' | 'mine'>('feed');

  const loadSettings = useCallback(() => {
    setError(null);
    servicesApi.feedSettings().then(setSettings).catch(setError);
  }, []);

  useEffect(() => {
    if (user) loadSettings();
  }, [user, loadSettings]);

  if (loading || !user) return <LoadingState />;

  // 404: the feed is for published masters only.
  const notPublished = error instanceof ApiError && error.status === 404;

  return (
    <div className="mx-auto max-w-2xl">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/me" className="hover:text-link">Кабінет</Link>
        <span>/</span>
        <span>Стрічка заявок</span>
      </div>
      <h1 className="mb-4 text-xl font-medium text-foreground">Стрічка заявок</h1>
      {notPublished ? (
        <EmptyState title="Стрічка відкривається після публікації профілю майстра"
          action={{ label: 'Перейти до профілю', href: '/me/master' }} />
      ) : error ? <ErrorState error={error} onRetry={loadSettings} />
        : !settings ? <LoadingState />
        : (
          <>
            <div className="mb-4 flex gap-2">
              <Button type="button" size="sm" variant={tab === 'feed' ? 'default' : 'outline'}
                aria-pressed={tab === 'feed'} onClick={() => setTab('feed')}>Нові заявки</Button>
              <Button type="button" size="sm" variant={tab === 'mine' ? 'default' : 'outline'}
                aria-pressed={tab === 'mine'} onClick={() => setTab('mine')}>Мої відгуки</Button>
            </div>
            {tab === 'feed' ? <Feed settings={settings} onSettings={setSettings} /> : <MyOffers />}
          </>
        )}
    </div>
  );
}

function Feed({ settings, onSettings }: { settings: FeedSettings; onSettings: (s: FeedSettings) => void }) {
  // null: the master's own city (plus calls within the region for a travelling master).
  const [city, setCity] = useState<{ id: number | null; name: string }>({ id: null, name: '' });
  const [notifyError, setNotifyError] = useState('');
  const fetchPage = useCallback((page: number) => servicesApi.feed(city.id, page), [city.id]);
  const list = usePaginatedList<FeedItem>(fetchPage);
  const { items, hasNext, busy, error, load } = list;

  useEffect(() => { load(); }, [load]);

  const toggleNotify = async (checked: boolean) => {
    setNotifyError('');
    try {
      onSettings(await servicesApi.setFeedNotify(checked));
    } catch (e) {
      setNotifyError(apiErrorText(e, 'Не вдалося зберегти.'));
    }
  };

  return (
    <>
      <label className="flex min-h-11 items-center gap-2 text-sm">
        <input type="checkbox" className="size-4" checked={settings.notify_open_requests}
          onChange={e => toggleNotify(e.target.checked)} />
        Сповіщати про нові заявки
      </label>
      {notifyError && <p role="alert" className="text-sm text-destructive">{notifyError}</p>}
      <p className="text-sm text-foreground" data-testid="feed-city">Місто: {city.id ? city.name : settings.city_name}</p>
      <details className="mb-4">
        <summary className="flex min-h-11 cursor-pointer items-center text-sm text-link">Інше місто</summary>
        <div className="space-y-3">
          <CityPicker city={city.id} cityName={city.name} onChange={(id, name) => setCity({ id, name })} />
          {city.id && (
            <Button type="button" size="sm" variant="outline" onClick={() => setCity({ id: null, name: '' })}>
              Повернутися до мого міста
            </Button>
          )}
        </div>
      </details>
      {busy ? <LoadingState />
        : error ? <ErrorState error={error} onRetry={load} />
        : items.length === 0 && !hasNext ? (
          <EmptyState title="Нових заявок немає" hint="Перевірте послуги та місто у профілі майстра." />
        ) : (
          <ul className="space-y-3">
            {items.map(item => (
              <li key={item.id} data-testid="feed-item" className={CARD_CLASS}>
                <p className="font-medium text-foreground">{item.category_name}</p>
                <FeedRequestSummary request={item} />
                <PhotoStrip photos={item.photos} />
                <p className="text-sm text-muted-foreground">Відгуків: {item.offers_count} з {MAX_OFFERS}</p>
                {item.my_offer ? <Offer offer={item.my_offer} onChange={load} />
                  : item.offers_count < MAX_OFFERS && <OfferForm requestId={item.id} onSent={load} />}
                <ReportRequest requestId={item.id} reported={item.reported} />
              </li>
            ))}
          </ul>
        )}
      {!busy && !error && <LoadMore list={list} />}
    </>
  );
}

/** The master's own offer with the way to take it back while the client has not decided. */
function Offer({ offer, onChange }: { offer: OwnOffer; onChange: () => void }) {
  const [error, setError] = useState('');
  const withdraw = async () => {
    setError('');
    try {
      await servicesApi.withdrawOffer(offer.id);
      onChange();
    } catch (e) {
      setError(apiErrorText(e, 'Не вдалося відкликати відгук.'));
    }
  };

  return (
    <div data-testid="my-offer" className="space-y-1 rounded-lg bg-secondary p-3 text-sm">
      <p className="font-medium text-foreground">
        Ваша ціна: {offerPriceLabel(offer)} · {OFFER_STATUS_LABELS[offer.status]}
      </p>
      <p className="whitespace-pre-line break-words text-foreground">{offer.text}</p>
      {offer.status === 'active' && (
        <Button type="button" size="sm" variant="outline" onClick={withdraw}>Відкликати</Button>
      )}
      {offer.status === 'chosen' && (
        <Link href="/me/master-requests" className="text-link underline">Телефон клієнта в заявках</Link>
      )}
      {error && <p role="alert" className="text-destructive">{error}</p>}
    </div>
  );
}

function MyOffers() {
  const list = usePaginatedList<MyOffer>(servicesApi.myOffers);
  const { items, hasNext, busy, error, load } = list;

  useEffect(() => { load(); }, [load]);

  if (busy) return <LoadingState />;
  if (error) return <ErrorState error={error} onRetry={load} />;
  if (items.length === 0 && !hasNext) return <EmptyState title="Ви ще не відгукувалися" />;

  return (
    <>
      <ul className="space-y-3">
        {items.map(item => (
          <li key={item.id} className={CARD_CLASS}>
            <p className="font-medium text-foreground">{item.request.category_name}</p>
            <FeedRequestSummary request={item.request} />
            <PhotoStrip photos={item.request.photos} />
            <Offer offer={item} onChange={load} />
          </li>
        ))}
      </ul>
      <LoadMore list={list} />
    </>
  );
}
