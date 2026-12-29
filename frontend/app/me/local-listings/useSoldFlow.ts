import { useRef, useState } from 'react';
import { dealsApi } from '@/api/deals';
import { localApi } from '@/api/local';
import { getErrorMessage } from '@/lib/errors';
import type { LocalListing, SoldWhereOption } from '@/lib/types';

interface Buyer { id: number; display_name: string; }
interface SoldModalState { listing: LocalListing; buyers: Buyer[]; loading: boolean; }
/**
 * «Де продали?» survey: options === null — the options are still loading; a loading error does not block the
 * sale.
 */
interface OffSiteState { listing: LocalListing; options: SoldWhereOption[] | null; busy: boolean; error: string; }

interface SoldFlowEvents {
  onProposed: () => void;
  onSoldOffSite: (id: number, updated: LocalListing) => void;
}

/** «Mark as sold»: a deal proposed to a buyer from the site, otherwise the question where it was sold. */
export function useSoldFlow({ onProposed, onSoldOffSite }: SoldFlowEvents) {
  const [soldModal, setSoldModal] = useState<SoldModalState | null>(null);
  const [proposingTo, setProposingTo] = useState<number | null>(null);
  const [soldError, setSoldError] = useState('');
  const [offSite, setOffSite] = useState<OffSiteState | null>(null);
  // Counts openings and closings of the buyer window: a late answer must not bring a closed one back.
  const opening = useRef(0);

  async function openSoldModal(l: LocalListing) {
    setSoldModal({ listing: l, buyers: [], loading: true });
    setSoldError('');
    const mine = ++opening.current;
    try {
      const buyers = await dealsApi.listingBuyers(l.id);
      if (mine !== opening.current) return;
      if (buyers.length === 0) {
        // nobody to propose a deal to: only the question where it was sold is left
        setSoldModal(null);
        openOffSite(l);
        return;
      }
      setSoldModal({ listing: l, buyers, loading: false });
    } catch (e) {
      if (mine !== opening.current) return;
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
      onProposed();
    } catch (err: unknown) {
      setSoldError(getErrorMessage(err));
    } finally {
      setProposingTo(null);
    }
  }

  function openOffSite(l: LocalListing) {
    setOffSite({ listing: l, options: null, busy: false, error: '' });
    localApi.soldWhereOptions()
      .then(options => setOffSite(prev => (prev && prev.listing.id === l.id ? { ...prev, options } : prev)))
      // The survey is optional: without the list only «Пропустити» is possible.
      .catch(() => setOffSite(prev => (prev && prev.listing.id === l.id ? { ...prev, options: [] } : prev)));
  }

  async function submitOffSite(soldWhere: number | null) {
    if (!offSite) return;
    const target = offSite.listing;
    setOffSite({ ...offSite, busy: true, error: '' });
    try {
      const updated = await localApi.markSold(target.id, soldWhere);
      setOffSite(null);
      onSoldOffSite(target.id, updated);
    } catch (e) {
      setOffSite(prev => (prev ? { ...prev, busy: false, error: getErrorMessage(e) } : prev));
    }
  }

  function sellOffSite() {
    if (!soldModal) return;
    setSoldModal(null);
    openOffSite(soldModal.listing);
  }

  return {
    soldModal, proposingTo, soldError, offSite,
    openSoldModal, handleProposeDeal, sellOffSite, submitOffSite,
    closeSoldModal: () => { opening.current += 1; setSoldModal(null); },
    closeOffSite: () => setOffSite(null),
  };
}
