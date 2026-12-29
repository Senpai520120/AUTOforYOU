// The Telegram channel name for the badge «від @канал» (task 9.57). Pure functions without imports: checked
// without a browser.
// The format mirrors the backend (local_listings.models.TELEGRAM_CHANNEL_RE): Latin letters, digits, _, 5-32
// characters, the first one a letter.
const CHANNEL_RE = /^[A-Za-z][A-Za-z0-9_]{4,31}$/;

export function isChannelName(channel: string | null | undefined): channel is string {
  return typeof channel === 'string' && CHANNEL_RE.test(channel);
}

/**
 * The link is built only from a verified name to a fixed host: javascript: and foreign domains are
 * impossible.
 */
export function channelUrl(channel: string | null | undefined): string | null {
  return isChannelName(channel) ? `https://t.me/${channel}` : null;
}
