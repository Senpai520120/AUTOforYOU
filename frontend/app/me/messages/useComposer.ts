import { useCallback, useState } from 'react';
import { sendMessage } from '@/api/messages';
import { isEmailNotVerified } from '@/lib/email-verify';
import { ApiError, getErrorMessage, tooManyMessagesText } from '@/lib/errors';
import type { ChatMessage } from '@/lib/types';

/** 4.7: a clear text for a send error; a 400 with the text field — under the input field. */
function sendErrorText(err: unknown): { field?: string; general?: string } {
  if (err instanceof ApiError) {
    if (err.status === 429) return { general: tooManyMessagesText(err.data) };
    // nginx refuses the whole request before the API sees it.
    if (err.status === 413) return { field: 'Фото разом завеликі: надішліть менше за один раз.' };
    const data = err.data as { text?: string[]; images?: string[]; detail?: string } | null;
    const fields = [...(data?.text ?? []), ...(data?.images ?? [])];
    if (err.status === 400 && fields.length) return { field: fields.join(' ') };
    if (err.status < 500 && typeof data?.detail === 'string') return { general: data.detail };
  }
  return { general: getErrorMessage(err) };
}

interface SendTarget {
  isShown: (id: number) => boolean;
  onSent: (id: number, msg: ChatMessage) => void;
}

/** The message being written: text, photos, sending it and why it was refused. */
export function useComposer(setError: (message: string) => void) {
  const [text, setText] = useState('');
  const [photos, setPhotos] = useState<File[]>([]);
  const [sending, setSending] = useState(false);
  const [fieldError, setFieldError] = useState('');
  const [notVerified, setNotVerified] = useState(false);

  // «Оновити» keeps what waits to be sent; another dialog must not get it.
  const reset = useCallback((switched: boolean) => {
    if (switched) {
      setText('');
      setPhotos([]);
    }
    setFieldError('');
  }, []);

  const changePhotos = (next: File[]) => { setPhotos(next); setFieldError(''); };

  const send = async (activeId: number | null, { isShown, onSent }: SendTarget) => {
    if ((!text.trim() && !photos.length) || !activeId || sending) return;
    const [sentText, sentPhotos] = [text, photos];
    // The dialog may be switched, or the text go on, while the server answers.
    const here = () => isShown(activeId);
    setSending(true);
    setNotVerified(false);
    setError('');
    setFieldError('');
    try {
      const msg = await sendMessage(activeId, text.trim(), photos);
      if (here()) {
        setText(now => (now.startsWith(sentText) ? now.slice(sentText.length).trimStart() : now));
        setPhotos(now => (now === sentPhotos ? [] : now));
      }
      onSent(activeId, msg);
    } catch (err) {
      if (isEmailNotVerified(err)) setNotVerified(true);
      else {
        // The text in the field is not cleared: the user corrects it and sends again.
        const { field, general } = sendErrorText(err);
        if (!here()) setError(`Повідомлення в попередньому діалозі не надіслано. ${field || general}`);
        else {
          if (field) setFieldError(field);
          if (general) setError(general);
        }
      }
    } finally {
      setSending(false);
    }
  };

  return { text, setText, photos, changePhotos, sending, fieldError, notVerified, reset, send };
}
