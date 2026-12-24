import { requireModule } from '@/lib/site-settings';

export default async function BookingCalendarLayout({ children }: { children: React.ReactNode }) {
  await requireModule('service_booking');
  return children;
}
