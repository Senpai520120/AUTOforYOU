'use client';
import { useId, useState } from 'react';
import Link from 'next/link';
import Modal from '@/components/ui/Modal';
import { useAuth } from '@/lib/auth-context';
import { reportsApi } from '@/api/reports';
import { ReportReason } from '@/lib/types';
import { ApiError, firstDataMessage, getErrorMessage } from '@/lib/errors';
import { CircleAlert, Flag } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { Label } from '@/components/shadcn/label';
import { Textarea } from '@/components/shadcn/textarea';
import { focusOnMount } from '@/lib/focus';
import { ICON_STROKE } from '@/lib/utils';
import { FIELD_CLASS } from '@/components/local/field-classes';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import { isEmailNotVerified } from '@/lib/email-verify';

/** What the complaint is about: an ad, or a person (their seller page or a dialogue with them). */
type Target = { listingId: number } | { sellerId: number } | { conversationId: number };

type Props = Target & { className?: string };

type Reason = { value: ReportReason; label: string };

const LISTING_REASONS: Reason[] = [
  { value: 'spam', label: 'Спам або реклама' },
  { value: 'wrong_info', label: 'Недостовірна інформація' },
  { value: 'inappropriate', label: 'Неприпустимий контент' },
  { value: 'fraud', label: 'Шахрайство' },
  { value: 'duplicate', label: 'Дублікат оголошення' },
  { value: 'wanted_or_pledge', label: 'Підозра на розшук або заставу' },
  { value: 'other', label: 'Інше' },
];

const USER_REASONS: Reason[] = [
  { value: 'fraud', label: 'Шахрайство' },
  { value: 'spam', label: 'Спам або реклама' },
  { value: 'insult', label: 'Образи' },
  { value: 'profile_photo', label: 'Неприйнятне фото' },
  { value: 'other', label: 'Інше' },
];

export default function ReportButton(props: Props) {
  const { className = '' } = props;
  const aboutUser = !('listingId' in props);
  const reasons = aboutUser ? USER_REASONS : LISTING_REASONS;
  const title = aboutUser ? 'Поскаржитися на користувача' : 'Поскаржитися';
  const { user, loading: authLoading } = useAuth();
  const reasonId = useId();
  const commentId = useId();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<ReportReason>(reasons[0].value);
  const [comment, setComment] = useState('');
  const [loading, setLoading] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState('');
  const [needsEmail, setNeedsEmail] = useState(false);

  // Nobody complains about themselves (the own seller page).
  if (authLoading) return null;
  if (!user && 'listingId' in props) {
    return (
      <Button asChild variant="ghost" className={className}>
        <Link href={`/login?next=${encodeURIComponent(`/local/${props.listingId}`)}`} rel="nofollow">
          <Flag strokeWidth={ICON_STROKE} aria-hidden="true" /> Поскаржитися
        </Link>
      </Button>
    );
  }
  if (!user || ('sellerId' in props && props.sellerId === user.id)) return null;
  // «Інше» about a person says nothing without the explanation; the server requires it too.
  const commentRequired = aboutUser && reason === 'other';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    setNeedsEmail(false);
    try {
      if ('listingId' in props) await reportsApi.create({ listing: props.listingId, reason, comment });
      else {
        const target = 'sellerId' in props ? { user: props.sellerId } : { conversation: props.conversationId };
        await reportsApi.createAboutUser({ ...target, reason, comment });
      }
      setDone(true);
    } catch (err: unknown) {
      // 10-Q6: the server's refusal reason from err.data (detail, non_field_errors, the first field).
      const fromServer = err instanceof ApiError && err.status < 500 ? firstDataMessage(err.data) : null;
      // 9.94: without an email the server's «підтвердіть email» leads nowhere; offer to add one.
      if (isEmailNotVerified(err) && !user.email) setNeedsEmail(true);
      else setError(fromServer ?? (err instanceof ApiError ? getErrorMessage(err) : 'Не вдалося подати скаргу.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <Button type="button" variant="ghost" size="sm" onClick={() => setOpen(true)}
        className={`text-muted-foreground hover:text-destructive ${className}`}>
        <Flag strokeWidth={ICON_STROKE} aria-hidden="true" />
        Поскаржитися
      </Button>

      {open && (
        <Modal title={title} onClose={() => setOpen(false)}>
          <div>

            {done ? (
              <div className="text-center py-4">
                <p ref={focusOnMount} tabIndex={-1} className="text-success font-medium mb-1 focus:outline-none">Скаргу подано.</p>
                <p className="text-sm text-muted-foreground">Ми розглянемо її найближчим часом.</p>
                <Button type="button" variant="secondary" onClick={() => { setOpen(false); setDone(false); }} className="mt-4">
                  Закрити
                </Button>
              </div>
            ) : (
              <form method="post" onSubmit={handleSubmit} className="space-y-4">
                <div>
                  <Label htmlFor={reasonId} className="mb-1.5">Причина</Label>
                  <select
                    id={reasonId}
                    value={reason}
                    onChange={e => setReason(e.target.value as ReportReason)}
                    className={FIELD_CLASS}
                  >
                    {reasons.map(r => (
                      <option key={r.value} value={r.value}>{r.label}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <Label htmlFor={commentId} className="mb-1.5">{commentRequired ? 'Що сталося?' : "Коментар (необов'язково)"}</Label>
                  <Textarea
                    id={commentId}
                    value={comment}
                    onChange={e => setComment(e.target.value)}
                    rows={3}
                    required={commentRequired}
                    className="resize-none"
                    placeholder="Опишіть проблему..."
                  />
                </div>
                {needsEmail && <EmailNotVerified />}
                {error && (
                  <p role="alert" className="flex items-start gap-2 text-sm text-destructive">
                    <CircleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
                    {error}
                  </p>
                )}
                <div className="flex gap-2 justify-end">
                  <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                    Скасувати
                  </Button>
                  <Button type="submit" variant="destructive" disabled={loading}>
                    {loading ? 'Надсилаємо...' : 'Подати скаргу'}
                  </Button>
                </div>
              </form>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}
