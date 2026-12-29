'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useRequireAuth } from '@/lib/use-require-auth';
import { localApi, MY_LISTING_SECTIONS, type MyListingSection, type MyListingsPage } from '@/api/local';
import { LocalListing } from '@/lib/types';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import { getErrorMessage } from '@/lib/errors';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import LoadMore from '@/components/ui/LoadMore';
import { usePaginatedList } from '@/lib/usePaginatedList';
import PromoteModal from '@/components/local/PromoteModal';
import DealerLimitCard from '@/components/dealers/DealerLimitCard';
import SubmitReadyDrafts from '@/components/dealers/SubmitReadyDrafts';
import PaymentStatusNotice from '@/components/local/PaymentStatusNotice';
import { useC2C } from '@/components/c2c/C2CProvider';
import { ClipboardList } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/shadcn/tabs';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import ListingCard from './ListingCard';
import SoldDialogs from './SoldDialogs';
import { isSection, SECTIONS } from './sections';
import { useSoldFlow } from './useSoldFlow';

interface ModalState {
  listingId: number;
  listingTitle: string;
  defaultType: 'bump' | 'top';
}

export default function MyLocalListingsPage() {
  const { user, loading } = useRequireAuth();
  // Paid services (promotion) — only with PAYMENTS_ENABLED; otherwise there are no buttons.
  const payments = useC2C().paymentsEnabled;
  // 9.14: the tab lives in the URL (?tab=), so a reload, a link and «back» keep it.
  const router = useRouter();
  const searchParams = useSearchParams();
  const tab = searchParams.get('tab');
  const section: MyListingSection = isSection(tab) ? tab : 'current';
  const [counts, setCounts] = useState<MyListingsPage['counts']>();
  const fetchPage = useCallback(async (page: number) => {
    const data = await localApi.myListings(section, page);
    setCounts(data.counts);
    return data;
  }, [section]);
  const list = usePaginatedList<LocalListing>(fetchPage, user ? `my-listings:${user.id}:${section}` : undefined);
  const { items: listings, setItems: setListings, busy: fetching, error: loadError, load } = list;
  // 8.4: minimum photos from /local/config/ for the «add photos» notice; a config error just hides the notice.
  const [minPhotos, setMinPhotos] = useState(0);
  useEffect(() => {
    let alive = true;
    localApi.config().then((c) => { if (alive) setMinPhotos(c.min_photos ?? 0); }).catch(() => undefined);
    return () => { alive = false; };
  }, []);
  // ?payment=<order_id> on the way back from LiqPay; kept after a tab change drops it from the address.
  const [paymentOrder] = useState(() => searchParams.get('payment'));
  const [modal, setModal] = useState<ModalState | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [toDelete, setToDelete] = useState<LocalListing | null>(null);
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

  // 4.3: hide / show again / free renewal; the listing in the list is replaced with the API response.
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

  const sold = useSoldFlow({
    onProposed: () => setNotice('Пропозицію угоди надіслано покупцю!'),
    onSoldOffSite: (id, updated) => {
      setListings(prev => prev.map(x => (x.id === id ? { ...x, ...updated } : x)));
      refreshCounts();
      setNotice('Оголошення позначено як продане.');
    },
  });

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

      <SoldDialogs flow={sold} />

      <CabinetBackLink />
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <h1 ref={headingRef} tabIndex={-1} className="text-2xl font-medium text-foreground focus:outline-none">Мої оголошення</h1>
        <div className="flex flex-wrap justify-end gap-2">
          {user.is_verified_dealer && (
            <Button asChild variant="outline">
              <Link href="/me/local-listings/import">Перенести оголошення</Link>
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

      {paymentOrder && (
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
            {listings.map(l => (
              <ListingCard
                key={l.id}
                listing={l}
                minPhotos={minPhotos}
                payments={payments}
                busy={busyId === l.id}
                onRun={runAction}
                onSold={sold.openSoldModal}
                onPromote={openPromote}
                onDelete={setToDelete}
              />
            ))}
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
