import type { KeyboardEvent } from 'react';

/**
 * Enter pressed by the user as a command. An input method (IME) also sends Enter to confirm the word being composed:
 * acting on it would send an unfinished text. keyCode 229 covers Safari, which clears isComposing too early.
 */
export function isPlainEnter(e: KeyboardEvent): boolean {
  return e.key === 'Enter' && !e.nativeEvent.isComposing && e.keyCode !== 229;
}
