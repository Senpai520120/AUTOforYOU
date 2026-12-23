import { BadgeCheck } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

export default function VerifiedMark() {
  return (
    <span className="inline-flex items-center gap-1 rounded-sm bg-success px-2 py-0.5 text-xs font-medium text-success-foreground">
      <BadgeCheck className="size-3.5" strokeWidth={ICON_STROKE} aria-hidden="true" />
      Перевірений
    </span>
  );
}
