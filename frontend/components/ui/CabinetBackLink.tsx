import Link from 'next/link';

interface Props {
  /** The list a page was opened from; the cabinet by default. */
  href?: string;
  label?: string;
}

/** The way back to the parent page, the same above the title of each page of the cabinet. */
export default function CabinetBackLink({ href = '/me', label = 'Кабінет' }: Props) {
  return (
    <Link href={href} className="mb-1 flex min-h-11 w-fit items-center text-sm text-link hover:underline print:hidden">
      ← {label}
    </Link>
  );
}
