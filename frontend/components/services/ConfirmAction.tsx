'use client';
import { useState } from 'react';
import { Button } from '@/components/shadcn/button';
import ConfirmDialog from '@/components/ui/ConfirmDialog';

interface Props {
  label: string;
  title: string;
  message: string;
  onConfirm: () => void;
}

/** A button whose action cannot be undone, so it asks first. */
export default function ConfirmAction({ label, title, message, onConfirm }: Props) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button type="button" size="sm" variant="outline" onClick={() => setOpen(true)}>{label}</Button>
      <ConfirmDialog open={open} title={title} message={message} confirmLabel={label} cancelLabel="Назад"
        onCancel={() => setOpen(false)} onConfirm={() => { setOpen(false); onConfirm(); }} />
    </>
  );
}
