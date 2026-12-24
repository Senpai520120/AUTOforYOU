import { CircleAlert } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

/** Помилка під полем; поле посилається на неї через aria-describedby. */
export default function FieldError({ id, text }: { id: string; text?: string }) {
  if (!text) return null;
  return (
    <span id={id} role="alert" className="mt-1.5 flex items-start gap-1.5 text-sm text-destructive">
      <CircleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
      <span>{text}</span>
    </span>
  );
}
