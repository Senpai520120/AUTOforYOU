import { appIcon, ICON_CONTENT_TYPE } from '@/lib/app-icon';

export const size = { width: 192, height: 192 };
export const contentType = ICON_CONTENT_TYPE;

export default function Icon() {
  return appIcon(size.width);
}
