'use client';
/** 9.24: the browser's own «Save as PDF»; what goes on the sheet is marked with `data-print-area`. */
import { Printer } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { ICON_STROKE } from '@/lib/utils';

export default function PrintButton() {
  return (
    <Button type="button" variant="outline" className="print:hidden" onClick={() => window.print()}>
      <Printer strokeWidth={ICON_STROKE} aria-hidden="true" />
      Зберегти як PDF
    </Button>
  );
}
