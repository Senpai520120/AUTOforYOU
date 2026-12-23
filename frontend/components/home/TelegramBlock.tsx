import { Send } from 'lucide-react';
import MetricClickZone from '@/components/home/MetricClickZone';
import ViberLink from '@/components/home/ViberLink';
import { Button } from '@/components/shadcn/button';
import { TELEGRAM_BLOCK_LABELS as L } from '@/lib/labels';
import { telegramBotUrl, telegramChannelUrl } from '@/lib/telegram-links';
import type { SiteSettings } from '@/lib/types';
import { ICON_STROKE } from '@/lib/utils';

/** Telegram bot and channel on the home page (13.19). No bot username in the settings = no block. */
export default function TelegramBlock({ settings }: { settings: SiteSettings | null }) {
  const botUrl = telegramBotUrl(settings);
  if (!botUrl) return null;
  const channelUrl = telegramChannelUrl(settings);
  return (
    <section aria-labelledby="telegram-heading" data-testid="home-telegram"
      className="flex flex-col gap-4 rounded-xl border border-border bg-card p-6 md:flex-row md:items-center md:justify-between">
      <h2 id="telegram-heading" className="flex items-center gap-2 text-lg font-medium text-card-foreground">
        <Send className="size-5 shrink-0 text-muted-foreground" strokeWidth={ICON_STROKE} aria-hidden="true" />
        {L.heading}
      </h2>
      <div className="flex flex-wrap gap-3">
        <MetricClickZone metric="telegram_click">
          <Button asChild variant="outline">
            <a href={botUrl} target="_blank" rel="noopener noreferrer">{L.bot}</a>
          </Button>
          {channelUrl && (
            <Button asChild variant="outline">
              <a href={channelUrl} target="_blank" rel="noopener noreferrer">{L.channel}</a>
            </Button>
          )}
        </MetricClickZone>
        {settings?.viber_url && (
          <Button asChild variant="outline">
            <ViberLink url={settings.viber_url} />
          </Button>
        )}
      </div>
    </section>
  );
}
