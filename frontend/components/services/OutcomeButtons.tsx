'use client';
import { useState } from 'react';
import { servicesApi } from '@/api/services';
import { Button } from '@/components/shadcn/button';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import { OUTCOME_LABELS, type ClientOutcome, type ClientServiceRequest } from '@/lib/services';

interface Props {
  request: ClientServiceRequest;
  act: (action: () => Promise<unknown>) => void;
}

/** The client's final word: one tap confirms a finished job, a failure asks once more. */
export default function OutcomeButtons({ request, act }: Props) {
  const [failure, setFailure] = useState<ClientOutcome | null>(null);
  if (request.client_outcome || (request.status !== 'accepted' && request.status !== 'done')) return null;
  const report = (outcome: ClientOutcome) => act(() => servicesApi.reportOutcome(request.id, outcome));

  return (
    <div className="space-y-2">
      <p className="text-sm text-muted-foreground">Чим закінчилася робота?</p>
      <div className="flex flex-wrap gap-2">
        {request.status === 'done' && (
          <Button type="button" size="sm" onClick={() => report('completed')}>{OUTCOME_LABELS.completed}</Button>
        )}
        {(['no_agreement', 'not_done'] as const).map(outcome => (
          <Button key={outcome} type="button" size="sm" variant="outline" onClick={() => setFailure(outcome)}>
            {OUTCOME_LABELS[outcome]}
          </Button>
        ))}
      </div>
      <ConfirmDialog open={failure !== null} title={failure ? OUTCOME_LABELS[failure] : ''}
        message="Це остаточна відповідь. Її бачите ви, майстер і модератор; публічно вона не показується."
        confirmLabel="Підтвердити"
        onCancel={() => setFailure(null)}
        onConfirm={() => { if (failure) report(failure); setFailure(null); }} />
    </div>
  );
}
