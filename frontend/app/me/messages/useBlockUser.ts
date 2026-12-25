import { useEffect, useRef, useState } from 'react';
import { setConversationBlock } from '@/api/messages';
import { getErrorMessage } from '@/lib/errors';
import type { ConversationBlockState, ConversationDetail } from '@/lib/types';

interface BlockOptions {
  active: ConversationDetail | null;
  watchThread: () => () => boolean;
  applyBlock: (id: number, block: ConversationBlockState) => void;
  setConfirmBlock: (open: boolean) => void;
  setError: (message: string) => void;
}

/** Block and unblock the other person, with the focus that follows the button. */
export function useBlockUser({ active, watchThread, applyBlock, setConfirmBlock, setError }: BlockOptions) {
  const [blockBusy, setBlockBusy] = useState(false);
  // Block and unblock replace each other: focus moves to the button that took the pressed one's place.
  const focusBlockButton = useRef(false);
  const blockButtonRef = useRef<HTMLButtonElement>(null);

  const changeBlock = async (blocked: boolean) => {
    if (!active) return;
    const id = active.id;
    const sameThread = watchThread();
    setBlockBusy(true);
    setError('');
    try {
      const block = await setConversationBlock(id, blocked);
      focusBlockButton.current = sameThread();
      applyBlock(id, block);
    } catch (e) {
      setError(getErrorMessage(e));
    } finally {
      setBlockBusy(false);
      setConfirmBlock(false);
    }
  };

  useEffect(() => {
    if (!focusBlockButton.current) return;
    focusBlockButton.current = false;
    blockButtonRef.current?.focus();
  }, [active?.block.blocked_by_me]);

  return { blockBusy, blockButtonRef, changeBlock };
}
