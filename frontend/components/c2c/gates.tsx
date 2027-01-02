import type { Metadata } from 'next';
import { redirect } from 'next/navigation';
import ComingSoon from '@/components/c2c/ComingSoon';
import { getC2CFlags } from '@/lib/c2c';
import { serverGetAuthed } from '@/lib/server-api';
import { failIfSettingsUnknown } from '@/lib/site-settings';
import type { User } from '@/lib/types';

/**
 * Access level to the page:
 * - section: requires C2C_ENABLED (catalog, card);
 * - social: C2C_ENABLED + posting open (messages, deals, saved searches);
 * - posting: the same, but with the closed message «Подача оголошень скоро відкриється» (+ guest → /login).
 */
export type C2CLevel = 'section' | 'social' | 'posting';

async function isOpen(level: C2CLevel) {
  const f = await getC2CFlags();
  if (!f.enabled) return { open: false, variant: 'section' as const, flags: f };
  if (level === 'section') return { open: true, variant: 'section' as const, flags: f };
  return { open: f.postingEnabled, variant: level === 'posting' ? ('posting' as const) : ('section' as const), flags: f };
}

/** noindex for a closed section; an open one — the page metadata unchanged. */
export async function c2cMetadata(level: C2CLevel): Promise<Metadata> {
  const { open } = await isOpen(level);
  return open ? {} : { robots: { index: false, follow: false } };
}

/** loginNext — if set, a guest with closed posting goes to sign-in (rather than seeing the stub). */
export async function C2CGate({
  level, children, loginNext,
}: { level: C2CLevel; children: React.ReactNode; loginNext?: string }) {
  const { open, variant, flags } = await isOpen(level);
  if (open) return children;
  // Closed because nobody answered is not «not launched yet».
  await failIfSettingsUnknown();
  // The section is disabled: the stub is shown by the parent layout /local, the redirect is not duplicated
  // here.
  if (flags.enabled && loginNext) {
    const user = await serverGetAuthed<User>('/api/v1/auth/profile/');
    if (!user) redirect(`/login?next=${encodeURIComponent(loginNext)}`);
  }
  return <ComingSoon variant={variant} />;
}
