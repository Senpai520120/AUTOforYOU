import { appIcon, ICON_CONTENT_TYPE } from '@/lib/app-icon';

export const size = { width: 512, height: 512 };
export const contentType = ICON_CONTENT_TYPE;

export default function LargeIcon() {
  return appIcon(size.width);
}
