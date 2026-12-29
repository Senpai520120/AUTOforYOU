import type { KeyboardEvent } from 'react';
import PhotoAttach from '@/components/messaging/PhotoAttach';
import { isPlainEnter } from '@/lib/keyboard';
import type { ConversationDetail } from '@/lib/types';

interface Props {
  conversationId: number;
  photoLimits: ConversationDetail['photo_limits'];
  /** Messages left before the first answer; null when there is no such limit. */
  waiting: number | null;
  text: string;
  photos: File[];
  sending: boolean;
  fieldError: string;
  onTextChange: (text: string) => void;
  onPhotosChange: (photos: File[]) => void;
  onSend: () => void;
}

export default function MessageComposer({
  conversationId, photoLimits, waiting, text, photos, sending, fieldError, onTextChange, onPhotosChange, onSend,
}: Props) {
  const handleKeyDown = (e: KeyboardEvent) => {
    if (isPlainEnter(e) && !e.shiftKey) { e.preventDefault(); onSend(); }
  };

  return (
    <div className="px-5 py-3 border-t border-border flex gap-2 items-end">
      <div className="flex-1 min-w-0">
        {waiting === null && (
          <PhotoAttach
            key={conversationId}
            photos={photos}
            limits={photoLimits}
            disabled={sending}
            onChange={onPhotosChange}
          />
        )}
        <textarea
          value={text}
          onChange={e => onTextChange(e.target.value)}
          onKeyDown={handleKeyDown}
          aria-label="Повідомлення" placeholder="Написати повідомлення… (Enter — надіслати)"
          aria-invalid={!!fieldError}
          disabled={waiting === 0}
          rows={2}
          className="w-full border border-border rounded-xl px-3 py-2 text-base md:text-sm resize-none focus:outline-none focus:ring-2 focus:ring-ring"
        />
        {fieldError && <p role="alert" className="text-xs text-destructive mt-1">{fieldError}</p>}
      </div>
      <button
        onClick={onSend}
        disabled={(!text.trim() && !photos.length) || sending || waiting === 0}
        className="bg-primary hover:bg-primary disabled:opacity-40 text-primary-foreground font-medium min-h-11 px-4 py-2 rounded-xl text-sm transition-colors"
      >
        {sending ? '…' : 'Надіслати'}
      </button>
    </div>
  );
}
