// Apart from site-settings.ts: that module reads the API on the server and cannot be imported by a client component.
import type { SiteSettings } from '@/lib/types';

/** Email for general requests: support_email, otherwise privacy_email. */
export function supportContact(s: SiteSettings | null): string {
  return s?.support_email || s?.privacy_email || '';
}
