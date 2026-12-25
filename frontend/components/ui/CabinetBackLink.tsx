import Link from 'next/link';

/** The way back to the cabinet, the same above the title of each of its pages. */
export default function CabinetBackLink() {
  return (
    <Link href="/me" className="mb-1 flex min-h-11 w-fit items-center text-sm text-link hover:underline">← Кабінет</Link>
  );
}
