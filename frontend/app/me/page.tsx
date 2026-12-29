import { serverGetAuthed } from '@/lib/server-api';
import type { User } from '@/lib/types';
import { getSiteSections } from '@/lib/sections.server';
import MeDashboard from './MeDashboard';

// serverGetAuthed reads the visitor's cookie — the page cannot be prerendered or cached.
export const dynamic = 'force-dynamic';

export default async function MePage() {
  // Check of authorized SSR (task 1.4): the server sees the session from the `access` cookie.
  // The cabinet itself is rendered on the client for now; SSR is moved to the tasks that need it (2.9).
  const [ssrUser, sections] = await Promise.all([serverGetAuthed<User>('/api/v1/auth/profile/'), getSiteSections()]);
  return (
    <div data-ssr-auth={ssrUser ? 'user' : 'guest'}>
      <MeDashboard sections={sections} />
    </div>
  );
}
