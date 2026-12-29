import { Button } from '@/components/shadcn/button';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import ScamWarningBanner from '@/components/trust/ScamWarningBanner';
import type { ConversationDetail } from '@/lib/types';
import MessageComposer from './MessageComposer';
import MessageList from './MessageList';
import ThreadHeader from './ThreadHeader';
import type { useBlockUser } from './useBlockUser';
import type { useComposer } from './useComposer';
import type { useThread } from './useThread';

interface Props {
  conversation: ConversationDetail;
  userId: number;
  activeId: number;
  thread: ReturnType<typeof useThread>;
  composer: ReturnType<typeof useComposer>;
  block: ReturnType<typeof useBlockUser>;
  confirmBlock: boolean;
  setConfirmBlock: (open: boolean) => void;
  onBack: () => void;
  onSend: () => void;
}

/** A loaded dialogue: who it is with, the messages and the place to answer. */
export default function ThreadView({
  conversation: active, userId, activeId, thread, composer, block, confirmBlock, setConfirmBlock, onBack, onSend,
}: Props) {
  const { loadingEarlier, loadEarlier, openConversation, logRef } = thread;
  const { blockButtonRef } = block;
  const other = active.participants.find(p => (p.is_me === undefined ? p.id !== userId : !p.is_me));
  const otherName = other?.display_name ?? 'Співрозмовник';
  // To the first author of a private dialog before the reply: text only, several messages.
  const waiting = active.messages_left ?? null;

  return (
    <>
      {/* Thread header */}
      <ThreadHeader
        conversation={active}
        other={other}
        otherName={otherName}
        blockButtonRef={blockButtonRef}
        onBack={onBack}
        onBlock={() => setConfirmBlock(true)}
        onRefresh={() => openConversation(activeId)}
      />

      {/* Messages */}
      <MessageList
        conversation={active}
        userId={userId}
        loadingEarlier={loadingEarlier}
        onLoadEarlier={loadEarlier}
        logRef={logRef}
      />

      {/* 8.6: prepayment banner above the input field — where both interlocutors are private persons. */}
      {(active.kind === 'direct' || active.subject_url?.startsWith('/local/')) && (
        <ScamWarningBanner className="mx-5 mt-3" />
      )}
      {waiting !== null && !active.block.blocked_by_me && (
        <p role="status" className="mx-5 mt-3 text-xs text-muted-foreground">
          {waiting > 0
            ? `До першої відповіді можна надіслати ще ${waiting} повідомл. без фото, посилань і контактів.`
            : 'Зачекайте на відповідь: тоді можна буде писати далі.'}
        </p>
      )}

      {/* Input */}
      {active.block.blocked_by_me ? (
        <div className="px-5 py-3 border-t border-border flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-muted-foreground">Ви заблокували цього користувача.</p>
          <Button
            ref={blockButtonRef}
            type="button"
            variant="outline"
            disabled={block.blockBusy}
            onClick={() => block.changeBlock(false)}
          >
            Розблокувати
          </Button>
        </div>
      ) : (
        <MessageComposer
          conversationId={activeId}
          photoLimits={active.photo_limits}
          waiting={waiting}
          text={composer.text}
          photos={composer.photos}
          sending={composer.sending}
          fieldError={composer.fieldError}
          onTextChange={composer.setText}
          onPhotosChange={composer.changePhotos}
          onSend={onSend}
        />
      )}
      <ConfirmDialog
        open={confirmBlock && activeId === active.id}
        title="Заблокувати користувача?"
        message={`${otherName} не зможе писати вам і пропонувати нові угоди. Уже запропоновані угоди та листування збережуться, розблокувати можна будь-коли.`}
        confirmLabel="Заблокувати"
        busy={block.blockBusy}
        onConfirm={() => block.changeBlock(true)}
        onCancel={() => setConfirmBlock(false)}
      />
    </>
  );
}
