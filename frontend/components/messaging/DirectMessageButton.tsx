'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { CircleAlert, MessageCircle } from 'lucide-react';
import { getDirectConversation, startDirectConversation, type DirectTarget } from '@/api/messages';
import { Button } from '@/components/shadcn/button';
import { Textarea } from '@/components/shadcn/textarea';
import ScamWarningBanner from '@/components/trust/ScamWarningBanner';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import Modal from '@/components/ui/Modal';
import { useAuth } from '@/lib/auth-context';
import { isEmailNotVerified } from '@/lib/email-verify';
import { ApiError, getErrorMessage, tooManyMessagesText } from '@/lib/errors';
import { useSignedInAction } from '@/lib/use-signed-in-action';
import { ICON_STROKE } from '@/lib/utils';

interface Props {
  target: DirectTarget;
  /** Public name of the page owner. */
  name: string;
  /** Id of the owner when the page knows it: one does not write to oneself. */
  ownerId?: number;
}

function errorText(err: unknown): string {
  if (!(err instanceof ApiError)) return getErrorMessage(err);
  if (err.status === 429) return tooManyMessagesText(err.data);
  const data = err.data as { text?: string[]; detail?: string } | null;
  if (data?.text?.length) return data.text.join(' ');
  return err.status < 500 && typeof data?.detail === 'string' ? data.detail : getErrorMessage(err);
}

/** «Написати» on the public page (9.71): an existing dialog opens; a new one starts from the window. */
export default function DirectMessageButton({ target, name, ownerId }: Props) {
  const signedIn = useSignedInAction({ returnHere: true });
  const router = useRouter();
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notVerified, setNotVerified] = useState(false);

  if (user && ownerId === user.id) return null;

  const openDialog = (id: number) => router.push(`/me/messages?conv=${id}`);

  const press = () => signedIn(async () => {
    setError('');
    setBusy(true);
    try {
      const { conversation_id: existing } = await getDirectConversation(target);
      if (existing) openDialog(existing);
      else setOpen(true);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  });

  // The text stays: the window also closes on an accidental click beside it.
  const close = () => { setOpen(false); setError(''); setNotVerified(false); };

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    setError('');
    setNotVerified(false);
    try {
      const res = await startDirectConversation(target, text.trim());
      openDialog(res.conversation_id);
    } catch (err) {
      if (isEmailNotVerified(err)) setNotVerified(true);
      else setError(errorText(err));
      setBusy(false);
    }
  };

  const alert = error && (
    <p role="alert" className="flex items-start gap-2 text-sm text-destructive">
      <CircleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
      {error}
    </p>
  );

  return (
    <div>
      <Button type="button" variant="outline" onClick={press} disabled={busy && !open}
        className="border-primary text-primary hover:bg-primary/5 hover:text-primary">
        <MessageCircle strokeWidth={ICON_STROKE} aria-hidden="true" />
        Написати
      </Button>
      {!open && alert}
      {open && (
        <Modal title={`Написати: ${name}`} onClose={close}>
          <form method="post" onSubmit={send} className="space-y-3">
            {notVerified && <EmailNotVerified />}
            {alert}
            <ScamWarningBanner />
            <p className="text-sm text-muted-foreground">
              Не надсилайте паролі, коди з SMS і дані карток. До відповіді можна надіслати лише кілька повідомлень
              без фото, посилань і контактів.
            </p>
            <Textarea value={text} onChange={e => setText(e.target.value)} maxLength={2000} rows={4} autoFocus
              aria-label="Ваше перше повідомлення" placeholder="Ваше перше повідомлення…" className="resize-none" />
            <div className="flex gap-2">
              <Button type="button" variant="outline" onClick={close} className="flex-1">Скасувати</Button>
              <Button type="submit" disabled={!text.trim() || busy} className="flex-1">
                {busy ? 'Надсилаю…' : 'Надіслати'}
              </Button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
