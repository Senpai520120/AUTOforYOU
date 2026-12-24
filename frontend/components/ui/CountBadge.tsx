/** A red counter; `text` says what is counted to those who cannot see the colour and the place. */
export default function CountBadge({ count, text, className = '' }: { count: number; text?: string; className?: string }) {
  return (
    <span className={`rounded-full bg-destructive px-1.5 text-xs font-medium text-destructive-foreground ${className}`}>
      <span aria-hidden={text ? true : undefined}>{count > 9 ? '9+' : count}</span>
      {text && <span className="sr-only">{text}</span>}
    </span>
  );
}
