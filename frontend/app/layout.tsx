import type { Metadata } from 'next';
import { IBM_Plex_Sans } from 'next/font/google';
import './globals.css';
import { cookies } from 'next/headers';
import { AuthProvider } from '@/lib/auth-context';
import Header from '@/components/layout/Header';
import Footer from '@/components/layout/Footer';
import CabinetSidebar from '@/components/layout/CabinetSidebar';
import UnreadCountsPoller from '@/components/layout/UnreadCountsPoller';
import AnnouncementBar from '@/components/layout/AnnouncementBar';
import LeadActionBar from '@/components/leads/LeadActionBar';
import { getShownSettings } from '@/lib/site-settings';
import { isCollapsedCookie, SIDEBAR_COOKIE } from '@/lib/cabinet-menu';
import { telegramBotUrl, telegramChannelUrl } from '@/lib/telegram-links';
import CookieBanner from '@/components/ui/CookieBanner';
import AnalyticsLoader from '@/components/analytics/AnalyticsLoader';
import AttributionCapture from '@/components/layout/AttributionCapture';
import NavigationTracker from '@/components/layout/NavigationTracker';
import FlashMessage from '@/components/ui/FlashMessage';
import SessionCheckNotice from '@/components/auth/SessionCheckNotice';
import { C2CProvider } from '@/components/c2c/C2CProvider';
import { getShownC2CFlags } from '@/lib/c2c';
import { getSiteSections } from '@/lib/sections.server';
import { SITE_URL } from '@/lib/config';

// IBM Plex Sans (OFL): variable font with full Cyrillic (incl. Ukrainian ґ є і ї) and tabular figures.
// next/font picks a size-adjusted fallback, so swapping does not shift the layout.
const plexSans = IBM_Plex_Sans({
  subsets: ['latin', 'cyrillic', 'cyrillic-ext'],
  display: 'swap',
  variable: '--font-plex-sans',
});

// Header/menu depend on C2C flags (task 6.7): rendered on each request,
// otherwise during build (backend unavailable) "section closed" would be baked in.
export const dynamic = 'force-dynamic';

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: 'AUTOforYOU — авто з США під ключ',
    template: '%s | AUTOforYOU',
  },
  description: 'Пригон авто з аукціонів США в Україну під ключ: доставка, розмитнення і калькулятор орієнтовної вартості.',
  openGraph: {
    siteName: 'AUTOforYOU',
    type: 'website',
    locale: 'uk_UA',
  },
  twitter: {
    card: 'summary_large_image',
  },
  robots: {
    index: true,
    follow: true,
  },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const [c2c, sections, settings] = await Promise.all([getShownC2CFlags(), getSiteSections(), getShownSettings()]);
  // Read on the server so that the first paint has the panel at its width.
  const sidebarCollapsed = isCollapsedCookie((await cookies()).get(SIDEBAR_COOKIE)?.value);
  return (
    // suppressHydrationWarning: the script of CookieBanner adds an attribute here before React starts.
    <html lang="uk" className={`${plexSans.variable} h-full`} suppressHydrationWarning>
      <body className="min-h-full flex flex-col bg-background text-foreground antialiased">
        <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-card focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-link focus:shadow-lg focus:ring-2 focus:ring-ring">Перейти до змісту</a>
        <AuthProvider>
          <C2CProvider flags={c2c}>
          <AttributionCapture />
          <NavigationTracker />
          {/* Before the header: a slow phone must get it in the first paint (it is the LCP element of short
              pages), and the keyboard reaches the choice early. It is position: fixed, so the look is the same. */}
          <CookieBanner initialHasGa4={Boolean(settings?.analytics?.ga4_id)}
            initialHasPostHog={Boolean(settings?.analytics?.posthog_key)}
            initialHasCf={Boolean(settings?.analytics?.cloudflare_token)} />
          <AnnouncementBar settings={settings} />
          <UnreadCountsPoller sections={sections} />
          <Header sections={sections} />
          {/* The panel stands beside <main>, not inside: it is navigation, not the content of the page. */}
          <div className="flex flex-1 w-full max-w-7xl mx-auto">
            <main id="main" tabIndex={-1} className="flex-1 min-w-0 px-4 py-8 focus:outline-none">
              <FlashMessage />
              <SessionCheckNotice />
              {children}
            </main>
            <CabinetSidebar sections={sections} initialCollapsed={sidebarCollapsed} />
          </div>
          <Footer />
          <LeadActionBar telegramUrl={telegramBotUrl(settings) || telegramChannelUrl(settings)}
            leadsOpen={!settings || Boolean(settings.partner_consent_text?.trim())} />
          <AnalyticsLoader />
          </C2CProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
