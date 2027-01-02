const TONES = {
  destructive: 'bg-destructive text-destructive-foreground',
  accent: 'bg-accent text-accent-foreground',
};

interface Props {
  count: number;
  /** Says what is counted to those who cannot see the colour and the place. */
  text?: string;
  tone?: keyof typeof TONES;
  /** No room for the number: a dot, the number stays for screen readers. */
  dot?: boolean;
  className?: string;
}

/** A counter: red in the header, lime in the dark menus. */
export default function CountBadge({ count, text, tone = 'destructive', dot = false, className = '' }: Props) {
  if (dot) {
    return (
      <span className={`size-2.5 rounded-full ${TONES[tone]} ${className}`}>
        <span className="sr-only">{text ?? count}</span>
      </span>
    );
  }
  return (
    <span className={`rounded-full px-1.5 text-xs font-medium ${TONES[tone]} ${className}`}>
      <span aria-hidden={text ? true : undefined}>{count > 9 ? '9+' : count}</span>
      {text && <span className="sr-only">{text}</span>}
    </span>
  );
}
