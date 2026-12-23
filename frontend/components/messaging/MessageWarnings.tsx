import Link from 'next/link';
import { TriangleAlert } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';
import { SAFE_DEAL_RULES_LABEL } from '@/lib/labels';
import type { MessageWarningKind } from '@/lib/types';

const TEXTS: Record<MessageWarningKind, string> = {
  prepayment: 'У повідомленні йдеться про передоплату. Безпечніше платити після огляду авто та перевірки документів.',
  card_request: 'У повідомленні йдеться про дані картки або код із SMS. Нікому не повідомляйте CVV і код із SMS, навіть іншій стороні угоди.',
  card: 'Це схоже на номер картки. Перед переказом перевірте, кому й за що платите, і не повідомляйте CVV і код із SMS.',
  messenger: 'Вас кличуть в інший месенджер. Там ми не зможемо допомогти, якщо щось піде не так.',
  link: 'Стороннє посилання. Не вводьте за ним дані картки, паролі чи код із SMS.',
};

/** 9.6: advice under another person's message; the reader may be the buyer or the seller. */
export default function MessageWarnings({ kinds }: { kinds: MessageWarningKind[] }) {
  if (!kinds.length) return null;
  return (
    <div role="note" data-testid="message-warning" className="mt-2 flex items-start gap-2 rounded-lg border border-warning bg-card p-2 text-xs text-foreground">
      <TriangleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
      <div>
        {kinds.map((kind) => <p key={kind}>{TEXTS[kind]}</p>)}
        <Link href="/rules" className="mt-1 inline-block font-medium underline hover:no-underline">{SAFE_DEAL_RULES_LABEL}</Link>
      </div>
    </div>
  );
}
