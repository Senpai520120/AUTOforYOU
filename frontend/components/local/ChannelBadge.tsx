// Badge «від @канал» (task 9.57): the listing was entered manually from a Telegram channel with the consent
// of its owner.
// The name check and link building are in lib/channel.ts.
import { channelUrl } from '@/lib/channel';

export default function ChannelBadge({ channel, className = '' }: { channel?: string | null; className?: string }) {
  const url = channelUrl(channel);
  if (!url) return null;
  return (
    <a
      href={url}
      target="_blank"
      rel="nofollow noopener noreferrer"
      data-testid="channel-badge"
      className={`relative z-10 inline-block text-xs bg-card text-link border border-border rounded-sm px-1.5 py-0.5 transition-colors hover:border-foreground/40 ${className}`}
    >
      від @{channel}
    </a>
  );
}
