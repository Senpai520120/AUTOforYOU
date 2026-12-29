'use client';
import { useState } from 'react';
import { FIELD_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';

export default function ReplyForm({ initial, onSubmit }: { initial: string; onSubmit: (reply: string) => void }) {
  const [reply, setReply] = useState(initial);
  return (
    <form method="post" className="space-y-2" onSubmit={e => { e.preventDefault(); onSubmit(reply.trim()); }}>
      <textarea aria-label="Відповідь на відгук" required rows={2} maxLength={1000} value={reply}
        onChange={e => setReply(e.target.value)} className={FIELD_CLASS} />
      <Button type="submit" size="sm" variant="outline">{initial ? 'Змінити відповідь' : 'Відповісти'}</Button>
    </form>
  );
}
