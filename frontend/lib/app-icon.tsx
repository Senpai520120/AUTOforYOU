import { ImageResponse } from 'next/og';

/** Graphite and lime of the design system (docs/design/DESIGN_SYSTEM.md); a picture has no CSS variables. */
export const ICON_BACKGROUND = '#111418';
const ICON_ACCENT = '#C6F432';

export const ICON_CONTENT_TYPE = 'image/png';

/**
 * The square app icon. The background goes to the edges and the letters stay in the middle, so a launcher
 * that cuts a circle out of it (a "maskable" icon) loses nothing.
 */
export function appIcon(side: number): ImageResponse {
  return new ImageResponse(
    <div
      style={{
        width: '100%',
        height: '100%',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        backgroundColor: ICON_BACKGROUND,
        color: ICON_ACCENT,
        fontSize: side * 0.34,
        fontWeight: 700,
      }}
    >
      A4U
    </div>,
    { width: side, height: side },
  );
}
