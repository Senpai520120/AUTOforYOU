import { appIcon, ICON_CONTENT_TYPE } from '@/lib/app-icon';

export const size = { width: 180, height: 180 };
export const contentType = ICON_CONTENT_TYPE;

export default function AppleIcon() {
  return appIcon(size.width);
}
