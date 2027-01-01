import type { Ref } from 'react';
import Link from 'next/link';
import ReportButton from '@/components/reports/ReportButton';
import Avatar from '@/components/ui/Avatar';
import type { ConversationDetail, MessageParticipant } from '@/lib/types';
import { ROLE_LABELS } from './conversation-text';

interface Props {
  conversation: ConversationDetail;
  other: MessageParticipant | undefined;
  otherName: string;
  blockButtonRef: Ref<HTMLButtonElement>;
  onBack: () => void;
  onBlock: () => void;
  onRefresh: () => void;
}

export default function ThreadHeader({ conversation: active, other, otherName, blockButtonRef, onBack, onBlock, onRefresh }: Props) {
  return (
    <div className="px-3 sm:px-5 py-3 border-b border-border flex flex-wrap items-center gap-x-3 gap-y-1">
      <button
        type="button"
        onClick={onBack}
        className="md:hidden shrink-0 text-sm text-link hover:underline min-h-11"
      >
        ← Назад
      </button>
      {other && <Avatar key={`avatar-${active.id}`} name={otherName} url={other.avatar_url} size={40} />}
      {active.kind === 'direct' ? (
        <div className="min-w-0">
          <span className="block font-medium text-foreground text-sm break-words">{otherName}</span>
          <span className="block text-xs text-muted-foreground">
            {[other && ROLE_LABELS[other.role ?? ''], active.subject_title].filter(Boolean).join(' · ')}
          </span>
          {active.subject_url && (
            <Link href={active.subject_url} className="inline-flex min-h-11 items-center text-xs text-link hover:underline">
              Переглянути сторінку →
            </Link>
          )}
        </div>
      ) : (
        <Link href={active.subject_url} className="group min-w-0">
          <span className="block font-medium text-foreground text-sm group-hover:text-link">{active.subject_title}</span>
          <span className="block text-xs text-link group-hover:underline">Переглянути оголошення →</span>
        </Link>
      )}
      {/* Only a dialogue between private people has someone to complain about, as with blocking. */}
      {active.block.can_block && (
        <ReportButton key={active.id} conversationId={active.id} className="ml-auto shrink-0" />
      )}
      {active.block.can_block && !active.block.blocked_by_me && (
        <button
          ref={blockButtonRef}
          type="button"
          onClick={onBlock}
          className="shrink-0 min-h-11 text-xs text-muted-foreground hover:text-destructive transition-colors"
        >
          Заблокувати
        </button>
      )}
      <button
        onClick={onRefresh}
        className={`${active.block.can_block ? '' : 'ml-auto '}text-xs text-muted-foreground hover:text-foreground transition-colors`}
        title="Оновити"
        aria-label="Оновити діалог"
      >
        <span aria-hidden="true">↻</span>
      </button>
    </div>
  );
}
