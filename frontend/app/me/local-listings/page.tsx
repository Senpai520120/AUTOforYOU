'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useRequireAuth } from '@/lib/use-require-auth';
import { localApi, MY_LISTING_SECTIONS, type MyListingSection, type MyListingsPage } from '@/api/local';
import { dealsApi } from '@/api/deals';
import { LocalListing, SoldWhereOption } from '@/lib/types';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import { getErrorMessage } from '@/lib/errors';
import Modal from '@/components/ui/Modal';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import LoadMore from '@/components/ui/LoadMore';
import { usePaginatedList } from '@/lib/usePaginatedList';
import PromoteModal from '@/components/local/PromoteModal';
import DealerLimitCard from '@/components/dealers/DealerLimitCard';
import SubmitReadyDrafts from '@/components/dealers/SubmitReadyDrafts';
import PaymentStatusNotice from '@/components/local/PaymentStatusNotice';
import { useC2C } from '@/components/c2c/C2CProvider';
import { ClipboardList, TriangleAlert } from 'lucide-react';
import { formatDate, formatNumber } from '@/lib/format';
import { Button } from '@/components/shadcn/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/shadcn/tabs';
import CabinetBackLink from '@/components/ui/CabinetBackLink';

/** 9.14: the label of a tab and what an empty one tells to do next. */
const SECTIONS: Record<MyListingSection, {
  label: string; emptyTitle: string; emptyHint: string; emptyAction?: { label: string; href: string };
}> = {
  current: {
    label: 'Поточні',
    emptyTitle: 'Оголошень ще немає',
    emptyHint: 'Подання безкоштовне. Продані та завершені оголошення — у вкладці «Архів».',
    emptyAction: { label: 'Подати перше оголошення', href: '/local/new' },
  },
  active: {
    label: 'Активні',
    emptyTitle: 'Активних оголошень немає',
    emptyHint: 'Подайте нове оголошення або поверніть приховане в каталог.',
    emptyAction: { label: 'Подати оголошення', href: '/local/new' },
  },
  pending: {
    label: 'На модерації',
    emptyTitle: 'Нічого не чекає на перевірку',
    emptyHint: 'Тут з’являються нові та змінені оголошення, поки їх перевіряє модератор.',
  },
  rejected: {
    label: 'Відхилені',
    emptyTitle: 'Відхилених немає',
    emptyHint: 'Якщо модератор відхилить або заблокує оголошення, причина буде тут.',
  },
  draft: {
    label: 'Чернетки',
    emptyTitle: 'Чернеток немає',
    emptyHint: 'Незавершене оголошення з’явиться тут.',
    emptyAction: { label: 'Подати оголошення', href: '/local/new' },
  },
  hidden: {
    label: 'Приховані',
    emptyTitle: 'Прихованих немає',
    emptyHint: 'Приховане оголошення не видно в каталозі, його можна будь-коли показати знову.',
  },
  archive: {
    label: 'Архів',
    emptyTitle: 'Архів порожній',
    emptyHint: 'Тут будуть продані, завершені та видалені оголошення.',
  },
};

const isSection = (value: string | null): value is MyListingSection =>
  (MY_LISTING_SECTIONS as readonly string[]).includes(value ?? '');

interface Buyer { id: number; display_name: string; }
interface SoldModalState { listing: LocalListing; buyers: Buyer[]; loading: boolean; }
/** Опитування «Де продали?»: options === null — варіанти ще вантажаться; помилка завантаження не блокує продаж. */
interface OffSiteState { listing: LocalListing; options: SoldWhereOption[] | null; busy: boolean; error: string; }

const STATUS_BADGE: Record<string, { label: string; cls: string }> = {
  active:   { label: 'Активне',         cls: 'bg-success/10 text-success' },
  pending:  { label: 'На модерації',    cls: 'bg-warning/15 text-foreground' },
  rejected: { label: 'Відхилено',       cls: 'bg-destructive/10 text-destructive' },
  hidden:   { label: 'Приховане',       cls: 'bg-muted text-muted-foreground' },
  sold:     { label: 'Продано',         cls: 'bg-link/10 text-link' },
  expired:  { label: 'Закінчилося',     cls: 'bg-muted text-muted-foreground' },
  blocked:  { label: 'Заблоковано',     cls: 'bg-destructive/10 text-destructive' },
  draft:    { label: 'Чернетка',        cls: 'bg-muted text-muted-foreground' },
  deleted:  { label: 'Видалено',        cls: 'bg-muted text-muted-foreground' },
};

/** A renewed ad may go to moderation instead of the catalog: its VIN is on another active ad by now. */
const renewedNotice = (l: LocalListing) =>
  l.status === 'pending'
    ? 'Оголошення передано на модерацію: авто з таким VIN уже є в каталозі.'
    : 'Оголошення продовжено.';

function daysUntil(dateStr: string | null): number | null {
  if (!dateStr) return null;
  return Math.ceil((new Date(dateStr).getTime() - Date.now()) / 86400000);
}

interface ModalState {
  listingId: number;
  listingTitle: string;
  defaultType: 'bump' | 'top';
}

export default function MyLocalListingsPage() {
  const { user, loading } = useRequireAuth();
  // Платні послуги (просування) — лише при PAYMENTS_ENABLED; інакше кнопок немає.
  const payments = useC2C().paymentsEnabled;
  // 9.14: the tab lives in the URL (?tab=), so a reload, a link and «back» keep it.
  const router = useRouter();
  const tab = useSearchParams().get('tab');
  const section: MyListingSection = isSection(tab) ? tab : 'current';
  const [counts, setCounts] = useState<MyListingsPage['counts']>();
  const fetchPage = useCallback(async (page: number) => {
    const data = await localApi.myListings(section, page);
    setCounts(data.counts);
    return data;
  }, [section]);
  const list = usePaginatedList<LocalListing>(fetchPage, user ? `my-listings:${user.id}:${section}` : undefined);
  const { items: listings, setItems: setListings, busy: fetching, error: loadError, load } = list;
  // 8.4: мінімум фото з /local/config/ — для плашки «додайте фото»; помилка конфігу плашку просто ховає.
  const [minPhotos, setMinPhotos] = useState(0);
  useEffect(() => {
    let alive = true;
    localApi.config().then((c) => { if (alive) setMinPhotos(c.min_photos ?? 0); }).catch(() => undefined);
    return () => { alive = false; };
  }, []);
  // ?payment=<order_id> після повернення з LiqPay; читається на клієнті (сторінка за авторизацією).
  const [paymentOrder, setPaymentOrder] = useState<string | null>(null);
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get('payment');
    if (id) setPaymentOrder(id);
  }, []);
  const [modal, setModal] = useState<ModalState | null>(null);
  const [soldModal, setSoldModal] = useState<SoldModalState | null>(null);
  const [proposingTo, setProposingTo] = useState<number | null>(null);
  const [soldError, setSoldError] = useState('');
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [toDelete, setToDelete] = useState<LocalListing | null>(null);
  const [offSite, setOffSite] = useState<OffSiteState | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  async function confirmDelete() {
    if (!toDelete) return;
    const target = toDelete;
    setActionError(null);
    setNotice(null);
    try {
      await localApi.remove(target.id);
      setListings(prev => prev.filter(l => l.id !== target.id));
      headingRef.current?.focus({ preventScroll: true }); // the pressed button is gone with its row
      refreshCounts();
    } catch (e) {
      setActionError(getErrorMessage(e));
    } finally {
      setToDelete(null);
    }
  }

  // The counters follow an action without reloading the rows the seller is looking at.
  function refreshCounts() {
    localApi.myListings(section).then(data => setCounts(data.counts)).catch(() => undefined);
  }

  async function openSoldModal(l: LocalListing) {
    setSoldModal({ listing: l, buyers: [], loading: true });
    setSoldError('');
    try {
      const buyers = await dealsApi.listingBuyers(l.id);
      if (buyers.length === 0) {
        // nobody to propose a deal to: only the question where it was sold is left
        setSoldModal(null);
        openOffSite(l);
        return;
      }
      setSoldModal({ listing: l, buyers, loading: false });
    } catch (e) {
      setSoldModal(prev => prev ? { ...prev, loading: false } : null);
      setSoldError(getErrorMessage(e));
    }
  }

  async function handleProposeDeal(buyerId: number) {
    if (!soldModal) return;
    setProposingTo(buyerId);
    setSoldError('');
    try {
      await dealsApi.propose(soldModal.listing.id, buyerId);
      setSoldModal(null);
      setNotice('Пропозицію угоди надіслано покупцю!');
    } catch (err: unknown) {
      setSoldError(getErrorMessage(err));
    } finally {
      setProposingTo(null);
    }
  }

  // 4.3: приховати / показати знову / безкоштовне продовження; оголошення в списку замінюється відповіддю API.
  async function runAction(l: LocalListing, action: () => Promise<LocalListing>, message: string | ((updated: LocalListing) => string)) {
    setBusyId(l.id);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await action();
      setListings(prev => prev.map(x => (x.id === l.id ? { ...x, ...updated } : x)));
      refreshCounts();
      setNotice(typeof message === 'string' ? message : message(updated));
    } catch (e) {
      setActionError(getErrorMessage(e));
    } finally {
      setBusyId(null);
    }
  }

  function openOffSite(l: LocalListing) {
    setOffSite({ listing: l, options: null, busy: false, error: '' });
    localApi.soldWhereOptions()
      .then(options => setOffSite(prev => (prev && prev.listing.id === l.id ? { ...prev, options } : prev)))
      // Опитування необов'язкове: без списку можна лише «Пропустити».
      .catch(() => setOffSite(prev => (prev && prev.listing.id === l.id ? { ...prev, options: [] } : prev)));
  }

  async function submitOffSite(soldWhere: number | null) {
    if (!offSite) return;
    const target = offSite.listing;
    setOffSite({ ...offSite, busy: true, error: '' });
    try {
      const updated = await localApi.markSold(target.id, soldWhere);
      setListings(prev => prev.map(x => (x.id === target.id ? { ...x, ...updated } : x)));
      setOffSite(null);
      refreshCounts();
      setNotice('Оголошення позначено як продане.');
    } catch (e) {
      setOffSite(prev => (prev ? { ...prev, busy: false, error: getErrorMessage(e) } : prev));
    }
  }

  function openSection(next: MyListingSection) {
    setActionError(null);
    setNotice(null);
    router.push(next === 'current' ? '/me/local-listings' : `/me/local-listings?tab=${next}`, { scroll: false });
  }

  function openPromote(l: LocalListing, type: 'bump' | 'top') {
    setModal({ listingId: l.id, listingTitle: `${l.make} ${l.model} ${l.year}`, defaultType: type });
  }

  if (loading || !user) return <LoadingState />;

  return (
    <div className="max-w-3xl mx-auto">
      {payments && modal && (
        <PromoteModal
          listingId={modal.listingId}
          listingTitle={modal.listingTitle}
          defaultType={modal.defaultType}
          onClose={() => setModal(null)}
        />
      )}

      {/* Sold / Propose Deal Modal */}
      {soldModal && (
        <Modal title="Позначити як продано" onClose={() => setSoldModal(null)}>
          <div>
            <p className="text-sm text-muted-foreground mb-4">
              {soldModal.listing.make} {soldModal.listing.model} {soldModal.listing.year} — оберіть покупця:
            </p>
            {soldModal.loading && <p className="text-muted-foreground text-sm py-4 text-center">Завантаження...</p>}
            {soldError && <p role="alert" className="text-destructive text-sm mb-2">{soldError}</p>}
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {soldModal.buyers.map(b => (
                <button
                  key={b.id}
                  onClick={() => handleProposeDeal(b.id)}
                  disabled={proposingTo === b.id}
                  className="w-full flex items-center justify-between border border-border hover:bg-link/10 rounded-lg px-4 py-2.5 text-sm text-left disabled:opacity-60"
                >
                  <span>{b.display_name}</span>
                </button>
              ))}
            </div>
            {!soldModal.loading && (
              <Button type="button" variant="outline" className="mt-3 w-full" onClick={() => { setSoldModal(null); openOffSite(soldModal.listing); }}>
                Покупця немає у списку
              </Button>
            )}
            <button
              onClick={() => setSoldModal(null)}
              className="mt-4 w-full text-sm text-muted-foreground hover:text-foreground"
            >
              Закрити
            </button>
          </div>
        </Modal>
      )}

      {/* 4.3 (G4.3): Опитування «Де продали?» (варіанти з адмінки) */}
      {offSite && (
        <Modal title="Де продали?" onClose={() => setOffSite(null)}>
          <div>
            <p className="text-sm text-muted-foreground mb-4">
              {offSite.listing.make} {offSite.listing.model} {offSite.listing.year}: допоможіть нам зрозуміти, де знайшовся покупець. Опитування необов&apos;язкове.
            </p>
            {offSite.error && <p role="alert" className="text-destructive text-sm mb-2">{offSite.error}</p>}
            {offSite.options === null && <p className="text-muted-foreground text-sm py-3 text-center">Завантаження...</p>}
            <div className="space-y-2">
              {(offSite.options ?? []).map(o => (
                <button
                  key={o.id}
                  type="button"
                  disabled={offSite.busy}
                  onClick={() => submitOffSite(o.id)}
                  className="w-full border border-border hover:bg-link/10 rounded-lg px-4 py-2.5 text-sm text-left disabled:opacity-60"
                >
                  {o.title}
                </button>
              ))}
            </div>
            <button
              type="button"
              disabled={offSite.busy}
              onClick={() => submitOffSite(null)}
              className="mt-4 w-full text-sm text-muted-foreground hover:text-foreground disabled:opacity-60"
            >
              Пропустити
            </button>
          </div>
        </Modal>
      )}

      <CabinetBackLink />
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <h1 ref={headingRef} tabIndex={-1} className="text-2xl font-medium text-foreground focus:outline-none">Мої оголошення</h1>
        <div className="flex flex-wrap justify-end gap-2">
          {user.is_verified_dealer && (
            <Button asChild variant="outline">
              <Link href="/me/local-listings/import">Завантажити з CSV</Link>
            </Button>
          )}
          <Link
            href="/local/new"
            className="inline-flex min-h-11 items-center bg-accent hover:bg-accent/90 text-accent-foreground font-medium px-4 py-2 rounded-lg text-sm"
          >
            + Нове оголошення
          </Link>
        </div>
      </div>

      {payments && paymentOrder && (
        <PaymentStatusNotice
          orderId={paymentOrder}
          onApplied={load}
        />
      )}

      {actionError && <p role="alert" className="mb-4 text-sm text-destructive bg-destructive/10 border border-destructive/40 rounded-lg px-3 py-2">{actionError}</p>}
      {notice && <p role="status" className="mb-4 text-sm text-success bg-success/10 border border-success/40 rounded-lg px-3 py-2">{notice}</p>}

      {user.is_verified_dealer && <DealerLimitCard version={JSON.stringify(counts ?? {})} />}
      {user.is_verified_dealer && section === 'draft' && (
        <SubmitReadyDrafts onDone={() => { load(); refreshCounts(); }} />
      )}

      <Tabs value={section} onValueChange={(value) => openSection(value as MyListingSection)}>
        <TabsList aria-label="Розділи моїх оголошень" className="h-auto flex-wrap justify-start">
          {MY_LISTING_SECTIONS.map(name => (
            <TabsTrigger
              key={name}
              value={name}
              aria-label={counts && `${SECTIONS[name].label}: ${counts[name]}`}
              className="h-9 flex-none px-3"
            >
              {SECTIONS[name].label}
              {counts && <span className="text-xs text-muted-foreground">{counts[name]}</span>}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value={section} className="pt-2">
        {fetching ? (
          <LoadingState />
        ) : loadError ? (
          <ErrorState error={loadError} onRetry={load} />
        ) : listings.length === 0 && !list.hasNext ? (
          <EmptyState
            icon={<ClipboardList className="size-6" strokeWidth={1.5} />}
            title={SECTIONS[section].emptyTitle}
            hint={SECTIONS[section].emptyHint}
            action={SECTIONS[section].emptyAction}
          />
        ) : (
          <div className="space-y-4">
            {listings.map(l => {
              const badge = STATUS_BADGE[l.status] ?? { label: l.status, cls: 'bg-muted text-muted-foreground' };
              const daysLeft = daysUntil(l.expires_at);
              const expiringSoon = l.status === 'active' && daysLeft !== null && daysLeft <= 3 && daysLeft >= 0;
              const isTop = l.promoted_until && new Date(l.promoted_until) > new Date();

              return (
                <div key={l.id} className={`bg-card border rounded-xl p-4 ${expiringSoon ? 'border-warning' : 'border-border'}`}>
                  <div className="flex items-start justify-between gap-4">
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        {/* A removed ad has no page any more */}
                        {l.status === 'deleted' ? (
                          <span className="font-medium text-foreground">{l.make} {l.model} {l.year}</span>
                        ) : (
                          <Link href={`/local/${l.id}`} className="font-medium text-foreground hover:text-link">
                            {l.make} {l.model} {l.year}
                          </Link>
                        )}
                        <span className={`text-xs px-2 py-0.5 rounded-sm font-medium ${badge.cls}`}>
                          {badge.label}
                        </span>
                        {isTop && (
                          <span className="text-xs px-2 py-0.5 rounded-sm font-medium bg-warning/15 text-foreground">
                            ТОП
                          </span>
                        )}
                      </div>
                      <p className="text-sm text-muted-foreground mt-1">
                        <span className="text-base font-medium text-foreground">{formatNumber(l.price)} {l.currency}</span>
                        {' · '}{l.city_name}, {l.region_name}
                        {' · '}{formatNumber(l.mileage_km)} км
                      </p>

                      {/* Термін дії */}
                      {l.expires_at && l.status === 'active' && daysLeft !== null && (
                        <p className={`mt-1 flex items-center gap-1 text-xs ${expiringSoon ? 'text-foreground font-medium' : 'text-muted-foreground'}`}>
                          {expiringSoon && <TriangleAlert className="size-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />}
                          Дійсне до {formatDate(l.expires_at)}
                          {daysLeft > 0 ? ` (${daysLeft} дн.)` : ' — закінчується сьогодні'}
                        </p>
                      )}
                      {l.status === 'expired' && (
                        <p className="mt-1 text-xs text-destructive">Термін дії закінчився. Продовжте оголошення безкоштовно.</p>
                      )}

                      {/* 4.3 (G1.3): блокування модератором — причина, без «Показати знову» і «Продовжити» */}
                      {l.status === 'blocked' && (
                        <div data-testid="blocked-notice" className="mt-2 bg-destructive/10 border border-destructive/40 rounded-lg p-3 text-sm text-destructive">
                          <strong>Заблоковано модератором.</strong>
                          {l.blocked_reason ? <> Причина: {l.blocked_reason}</> : null}
                        </div>
                      )}

                      {/* Причина відхилення */}
                      {l.status === 'rejected' && l.rejection_reason && (
                        <div className="mt-2 bg-destructive/10 border border-destructive/40 rounded-lg p-3 text-sm text-destructive">
                          <strong>Причина відхилення:</strong> {l.rejection_reason}
                        </div>
                      )}

                      {l.status === 'pending' && (
                        <p className="mt-2 text-xs text-foreground bg-warning/15 rounded px-2 py-1 inline-block">
                          Очікує перевірки модератором
                        </p>
                      )}
                      {minPhotos > 0 && (l.status === 'pending' || l.status === 'draft')
                        && (l.photos_count ?? l.images.length) < minPhotos && (
                        <p role="status" className="mt-2 text-xs text-foreground bg-warning/15 border border-warning rounded px-2 py-1">
                          Додайте щонайменше {minPhotos} фото, щоб оголошення пройшло модерацію.{' '}
                          <Link href={`/local/${l.id}/edit`} className="underline">Додати фото</Link>
                        </p>
                      )}
                    </div>

                    <span className="text-xs text-muted-foreground whitespace-nowrap">
                      {formatDate(l.created_at)}
                    </span>
                  </div>

                  {/* Actions */}
                  <div className="mt-3 border-t border-border pt-3 flex gap-2 flex-wrap">
                    {l.status === 'rejected' ? (
                      <Link
                        href={`/local/${l.id}/edit`}
                        className="text-sm bg-primary hover:bg-primary text-primary-foreground px-3 py-1.5 rounded-lg transition-colors"
                      >
                        Редагувати і надіслати знову
                      </Link>
                    ) : (l.status === 'active' || l.status === 'pending' || l.status === 'hidden') ? (
                      <Link
                        href={`/local/${l.id}/edit`}
                        className="text-sm border border-input hover:bg-muted text-foreground px-3 py-1.5 rounded-lg transition-colors"
                      >
                        Редагувати
                      </Link>
                    ) : l.status === 'draft' ? (
                      <>
                        <Link
                          href={`/local/${l.id}/edit`}
                          className="text-sm border border-input hover:bg-muted text-foreground px-3 py-1.5 rounded-lg transition-colors"
                        >
                          Редагувати та додати фото
                        </Link>
                        <button
                          onClick={() => runAction(l, () => localApi.submitDraft(l.id), 'Оголошення надіслано на модерацію.')}
                          disabled={busyId === l.id}
                          className="text-sm bg-primary hover:bg-primary/90 text-primary-foreground px-3 py-1.5 rounded-lg transition-colors disabled:opacity-60"
                        >
                          Надіслати на модерацію
                        </button>
                      </>
                    ) : null}

                    {l.status !== 'deleted' && (
                      <Link
                        href={`/me/local-listings/${l.id}/stats`}
                        className="text-sm border border-input hover:bg-muted text-foreground px-3 py-1.5 rounded-lg transition-colors"
                      >
                        Статистика
                      </Link>
                    )}

                    {/* 4.3 (Q9): продовження безкоштовне, одним кліком; can_renew рахує бекенд */}
                    {l.can_renew && (
                      <button
                        onClick={() => runAction(l, () => localApi.renew(l.id), renewedNotice)}
                        disabled={busyId === l.id}
                        className="text-sm bg-success hover:bg-success text-success-foreground px-3 py-1.5 rounded-lg transition-colors disabled:opacity-60"
                      >
                        Продовжити безкоштовно
                      </button>
                    )}
                    {l.status === 'hidden' && (
                      <button
                        onClick={() => runAction(l, () => localApi.setStatus(l.id, 'active'), 'Оголошення знову в каталозі.')}
                        disabled={busyId === l.id}
                        className="text-sm border border-input hover:bg-muted text-foreground px-3 py-1.5 rounded-lg transition-colors disabled:opacity-60"
                      >
                        Показати знову
                      </button>
                    )}
                    {l.status === 'active' && (
                      <>
                        <button
                          onClick={() => openSoldModal(l)}
                          className="text-sm bg-success hover:bg-success text-success-foreground px-3 py-1.5 rounded-lg transition-colors"
                        >
                          Позначити проданим
                        </button>
                        <button
                          onClick={() => runAction(l, () => localApi.setStatus(l.id, 'hidden'), 'Оголошення приховано з каталогу.')}
                          disabled={busyId === l.id}
                          className="text-sm border border-input hover:bg-muted text-foreground px-3 py-1.5 rounded-lg transition-colors disabled:opacity-60"
                        >
                          Приховати
                        </button>
                        {payments && (
  <button
                          onClick={() => openPromote(l, 'bump')}
                          className="text-sm border border-link/40 hover:bg-link/10 text-link px-3 py-1.5 rounded-lg transition-colors"
                        >
                          ⬆️ Підняти
                        </button>
                        )}
                        {payments && (
  <button
                          onClick={() => openPromote(l, 'top')}
                          className="text-sm border border-warning hover:bg-warning/15 text-foreground px-3 py-1.5 rounded-lg transition-colors"
                        >
                          ТОП
                        </button>
                        )}
                      </>
                    )}

                    {(l.status !== 'sold' && l.status !== 'expired' && l.status !== 'blocked' && l.status !== 'deleted') && (
                      <button
                        onClick={() => setToDelete(l)}
                        className="text-sm border border-destructive/40 hover:bg-destructive/10 text-destructive px-3 py-1.5 rounded-lg transition-colors"
                      >
                        Видалити
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
        {!fetching && !loadError && <LoadMore list={list} />}
        </TabsContent>
      </Tabs>
      <ConfirmDialog
        open={toDelete !== null}
        title="Видалити оголошення?"
        message={toDelete ? `${toDelete.make} ${toDelete.model} ${toDelete.year}. Оголошення буде видалено з сайту. Історія угод і відгуків збережеться.` : undefined}
        confirmLabel="Видалити оголошення"
        onConfirm={confirmDelete}
        onCancel={() => setToDelete(null)}
      />
    </div>
  );
}
