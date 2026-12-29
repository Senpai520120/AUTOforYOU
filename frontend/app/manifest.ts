import type { MetadataRoute } from 'next';
import { ICON_BACKGROUND, ICON_CONTENT_TYPE } from '@/lib/app-icon';
import { SITE_NAME } from '@/lib/site';

/** The page background of the design system: shown while the app starts. */
const SPLASH_BACKGROUND = '#F4F5F7';

/** Lets the site be put on the phone's screen. No service worker: nothing is kept offline. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: `${SITE_NAME} — авто з США під ключ`,
    short_name: SITE_NAME,
    lang: 'uk',
    start_url: '/',
    display: 'standalone',
    theme_color: ICON_BACKGROUND,
    background_color: SPLASH_BACKGROUND,
    icons: [
      { src: '/icon', sizes: '192x192', type: ICON_CONTENT_TYPE, purpose: 'any' },
      { src: '/icon1', sizes: '512x512', type: ICON_CONTENT_TYPE, purpose: 'any' },
      { src: '/icon1', sizes: '512x512', type: ICON_CONTENT_TYPE, purpose: 'maskable' },
    ],
  };
}
