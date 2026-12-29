'use client';
import Modal from '@/components/ui/Modal';
import { Button } from '@/components/shadcn/button';
import { useSingleFlight } from '@/lib/use-single-flight';

interface Props {
  open: boolean;
  title: string;
  message?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  busy?: boolean;
  /** A second press waits for the returned promise. */
  onConfirm: () => unknown;
  onCancel: () => void;
}

/** Confirmation instead of window.confirm. Focus is on «Скасувати» (Esc and the focus trap are in Modal). */
export default function ConfirmDialog({
  open, title, message, confirmLabel = 'Видалити', cancelLabel = 'Скасувати', busy, onConfirm, onCancel,
}: Props) {
  const once = useSingleFlight();
  if (!open) return null;
  return (
    <Modal title={title} onClose={onCancel} maxWidth="max-w-sm">
      {message && <p className="text-sm text-muted-foreground">{message}</p>}
      <div className="flex justify-end gap-3 mt-5">
        <Button autoFocus type="button" variant="outline" onClick={onCancel}>
          {cancelLabel}
        </Button>
        <Button type="button" variant="destructive" disabled={busy} onClick={() => once(onConfirm)} className="font-medium">
          {confirmLabel}
        </Button>
      </div>
    </Modal>
  );
}
