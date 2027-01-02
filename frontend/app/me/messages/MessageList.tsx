import { useRef, useState, type Ref } from 'react';
import PhotoViewer from '@/components/local/PhotoViewer';
import MessagePhotos from '@/components/messaging/MessagePhotos';
import MessageWarnings from '@/components/messaging/MessageWarnings';
import { API_URL } from '@/lib/config';
import { timeAgo } from '@/lib/format';
import type { ConversationDetail } from '@/lib/types';

interface Props {
  conversation: ConversationDetail;
  userId: number;
  loadingEarlier: boolean;
  onLoadEarlier: () => void;
  logRef: Ref<HTMLDivElement>;
}

export default function MessageList({ conversation: active, userId, loadingEarlier, onLoadEarlier, logRef }: Props) {
  // By id: messages that arrive or load meanwhile must not swap the photo on the screen.
  const [openPhoto, setOpenPhoto] = useState<number | null>(null);
  const opener = useRef<HTMLElement>(null);
  const photos = active.messages.flatMap(m => m.images.map(photo => ({
    id: photo.id,
    src: `${API_URL}${photo.url}`,
    alt: `Фото від ${(m.is_me ?? m.sender === userId) ? 'вас' : m.sender_name}`,
  })));
  const photoIndex = photos.findIndex(p => p.id === openPhoto);

  return (
    <>
    {/* Outside the log, otherwise a screen reader would announce it as a new message. */}
    {photoIndex >= 0 && (
      <PhotoViewer
        photos={photos}
        index={photoIndex}
        onIndexChange={i => setOpenPhoto(photos[i].id)}
        onClose={() => {
          setOpenPhoto(null);
          opener.current?.focus();
        }}
        label="Фото з листування на весь екран"
        direct
      />
    )}
    {/* Focusable for scrolling with the keyboard. No scroll anchoring: useChatScroll keeps the place itself. */}
    <div ref={logRef} role="log" aria-label="Листування" aria-live="polite" aria-relevant="additions" tabIndex={0}
      className="flex-1 min-h-32 overflow-y-auto [overflow-anchor:none] px-5 py-4 space-y-3 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring">
      {active.has_earlier && (
        <div className="text-center">
          <button type="button" onClick={onLoadEarlier} disabled={loadingEarlier}
            className="text-xs text-link hover:underline disabled:opacity-50">
            {loadingEarlier ? 'Завантаження…' : 'Завантажити раніші'}
          </button>
        </div>
      )}
      {active.messages.length === 0 ? (
        <div className="text-center text-muted-foreground text-sm mt-8">Немає повідомлень</div>
      ) : (
        active.messages.map(msg => {
          const isMine = msg.is_me ?? msg.sender === userId;
          return (
            <div key={msg.id} className={`flex ${isMine ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[85%] sm:max-w-[70%] rounded-2xl px-4 py-2 text-sm ${isMine ? 'bg-primary text-primary-foreground' : 'bg-muted text-foreground'}`}>
                {!isMine && (
                  <div className="text-xs font-medium mb-1 text-muted-foreground">{msg.sender_name}</div>
                )}
                <MessagePhotos photos={msg.images} author={isMine ? 'вас' : msg.sender_name}
                  onOpen={(photo, element) => { opener.current = element; setOpenPhoto(photo.id); }} />
                {msg.text && <p className="whitespace-pre-wrap break-words">{msg.text}</p>}
                {/* The sender deleted their account: the photos went with it. */}
                {!msg.text && !msg.images.length && <p className="italic">Фото видалено</p>}
                <MessageWarnings kinds={msg.warnings ?? []} />
                <div className={`text-xs mt-1 ${isMine ? 'text-primary-foreground/70' : 'text-muted-foreground'} text-right`}>
                  {timeAgo(msg.created_at)}
                  {isMine && msg.read_at && <span className="ml-1">✓</span>}
                </div>
              </div>
            </div>
          );
        })
      )}
    </div>
    </>
  );
}
