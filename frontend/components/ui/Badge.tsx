type Variant = 'default' | 'success' | 'warning' | 'danger' | 'info';

// The text always has contrast >= 4.5:1 (see docs/design/DESIGN_SYSTEM.md); the status is duplicated by text.
const styles: Record<Variant, string> = {
  default: 'bg-secondary text-secondary-foreground',
  success: 'bg-success text-success-foreground',
  warning: 'bg-warning text-warning-foreground',
  danger: 'bg-destructive/10 text-destructive',
  info: 'bg-link/10 text-link',
};

export default function Badge({ children, variant = 'default' }: {
  children: React.ReactNode;
  variant?: Variant;
}) {
  return (
    <span className={`inline-block px-2 py-0.5 rounded-sm text-xs font-medium ${styles[variant]}`}>
      {children}
    </span>
  );
}
