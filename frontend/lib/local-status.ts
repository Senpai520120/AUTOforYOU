import type { LocalStatus } from './types';

/** An ad anyone may see; the page and the share image treat the other statuses as private. */
export const PUBLIC_STATUSES: readonly LocalStatus[] = ['active', 'sold'];
