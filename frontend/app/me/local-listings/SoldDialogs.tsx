import Modal from '@/components/ui/Modal';
import { Button } from '@/components/shadcn/button';
import type { useSoldFlow } from './useSoldFlow';

type SoldFlow = ReturnType<typeof useSoldFlow>;

/** The buyer modal and the «where was it sold» poll that follows it; at most one of them is open. */
export default function SoldDialogs({ flow }: { flow: SoldFlow }) {
  const {
    soldModal, proposingTo, soldError, offSite,
    handleProposeDeal, sellOffSite, submitOffSite, closeSoldModal, closeOffSite,
  } = flow;
  return (
    <>
      {/* Sold / Propose Deal Modal */}
      {soldModal && (
        <Modal title="Позначити як продано" onClose={closeSoldModal}>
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
                  disabled={proposingTo !== null}
                  className="w-full flex items-center justify-between border border-border hover:bg-link/10 rounded-lg px-4 py-2.5 text-sm text-left disabled:opacity-60"
                >
                  <span>{b.display_name}</span>
                </button>
              ))}
            </div>
            {!soldModal.loading && (
              <Button type="button" variant="outline" className="mt-3 w-full" onClick={sellOffSite}>
                Покупця немає у списку
              </Button>
            )}
            <button
              onClick={closeSoldModal}
              className="mt-4 w-full text-sm text-muted-foreground hover:text-foreground"
            >
              Закрити
            </button>
          </div>
        </Modal>
      )}

      {/* 4.3 (G4.3): «Де продали?» survey (the options come from the admin) */}
      {offSite && (
        <Modal title="Де продали?" onClose={closeOffSite}>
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
    </>
  );
}
