import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { ImageResponse } from 'next/og';

/** Graphite of the design system (docs/design/DESIGN_SYSTEM.md); a picture has no CSS variables. */
export const ICON_BACKGROUND = '#111418';

export const ICON_CONTENT_TYPE = 'image/png';

/** Width to height of assets/app-icon-car.png. */
const CAR_RATIO = 640 / 482;

/**
 * The square app icon: the car from the front. The background goes to the edges and the car fits into the middle
 * circle, so a launcher that cuts a circle out of it (a "maskable" icon) loses nothing. favicon.ico is the same car,
 * drawn larger with rounded corners.
 */
export async function appIcon(side: number): Promise<ImageResponse> {
  const car = await readFile(join(process.cwd(), 'assets/app-icon-car.png'), 'base64');
  const width = Math.round(side * 0.64);
  return new ImageResponse(
    <div
      style={{
        width: '100%',
        height: '100%',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        backgroundColor: ICON_BACKGROUND,
      }}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- next/image does not work inside ImageResponse */}
      <img alt="" src={`data:image/png;base64,${car}`} width={width} height={Math.round(width / CAR_RATIO)} />
    </div>,
    { width: side, height: side },
  );
}
