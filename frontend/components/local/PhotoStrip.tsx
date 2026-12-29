'use client';
import { useEffect, useRef } from 'react';

/**
 * Photos side by side in a CSS scroll-snap strip, so a finger can swipe them; `index` and the scroll position
 * follow each other. Only the neighbours of the current photo are rendered, so the rest are not downloaded.
 */
export default function PhotoStrip({ count, index, onIndexChange, testId, renderPhoto }: {
  count: number;
  index: number;
  onIndexChange: (index: number) => void;
  testId: string;
  renderPhoto: (i: number, current: boolean) => React.ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const indexRef = useRef(index);

  useEffect(() => {
    indexRef.current = index;
    const el = ref.current!;
    // A swipe has already brought the photo here: moving it again would cut the gesture off.
    if (el.clientWidth && Math.round(el.scrollLeft / el.clientWidth) !== index) el.scrollLeft = index * el.clientWidth;
  }, [index]);

  // A new width (rotation, a dialog that has just opened) moves the photos under the old position.
  useEffect(() => {
    const el = ref.current!;
    const observer = new ResizeObserver(() => { el.scrollLeft = indexRef.current * el.clientWidth; });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      data-testid={testId}
      tabIndex={-1}
      onScroll={(e) => {
        const { scrollLeft, clientWidth } = e.currentTarget;
        if (!clientWidth) return;
        const shown = Math.round(scrollLeft / clientWidth);
        if (shown !== index && shown >= 0 && shown < count) onIndexChange(shown);
      }}
      className="flex size-full snap-x snap-mandatory overflow-x-auto overflow-y-hidden overscroll-x-contain [scrollbar-width:none]"
    >
      {Array.from({ length: count }, (_, i) => (
        <div key={i} inert={i !== index} className="relative h-full w-full shrink-0 snap-center snap-always">
          {Math.abs(i - index) <= 1 && renderPhoto(i, i === index)}
        </div>
      ))}
    </div>
  );
}
