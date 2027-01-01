import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import {
  AVATAR_COLOURS, AVATAR_MAX_FILE_MB, avatarColour, avatarFileError, avatarInitial, avatarSizeError, clampCrop,
  cropRect, initialCrop, maxZoom, outputSide, ownDisplayName, panCrop, zoomCrop,
} from './avatar';

const wide = { width: 1600, height: 800 };
const MB = 1024 * 1024;

describe('chosen file', () => {
  it('accepts the three picture types up to the limit', () => {
    for (const type of ['image/jpeg', 'image/png', 'image/webp']) {
      expect(avatarFileError({ type, size: AVATAR_MAX_FILE_MB * MB })).toBeNull();
    }
  });

  it('refuses another type and a heavier file', () => {
    expect(avatarFileError({ type: 'image/gif', size: 10 })).toMatch('JPEG');
    expect(avatarFileError({ type: 'image/jpeg', size: AVATAR_MAX_FILE_MB * MB + 1 })).toMatch('завеликий');
  });

  it('refuses a picture with a short side under 200', () => {
    expect(avatarSizeError({ width: 900, height: 199 })).toMatch('замале');
    expect(avatarSizeError({ width: 200, height: 200 })).toBeNull();
  });
});

describe('crop', () => {
  it('starts with the middle square', () => {
    expect(cropRect(initialCrop(wide), wide)).toEqual({ left: 400, top: 0, side: 800 });
  });

  it('never zooms past four times nor under the smallest side', () => {
    expect(maxZoom(wide)).toBe(4);
    expect(maxZoom({ width: 400, height: 900 })).toBe(2);
    expect(maxZoom({ width: 200, height: 200 })).toBe(1);
    expect(clampCrop({ x: 800, y: 400, zoom: 9 }, wide).zoom).toBe(4);
    expect(clampCrop({ x: 800, y: 400, zoom: 0.2 }, wide).zoom).toBe(1);
  });

  it('stays inside the picture', () => {
    expect(cropRect(clampCrop({ x: -50, y: 9000, zoom: 2 }, wide), wide)).toEqual({ left: 0, top: 400, side: 400 });
  });

  it('moves against the drag, in picture pixels', () => {
    // 100 px of a 200 px view are half of the 800 px square.
    expect(panCrop(initialCrop(wide), wide, 100, 0, 200).x).toBe(400);
    expect(panCrop(initialCrop(wide), wide, -100, 0, 200).x).toBe(1200);
    expect(panCrop({ x: 800, y: 400, zoom: 2 }, wide, 0, 50, 200).y).toBe(300);
  });

  it('keeps the point under the cursor while zooming', () => {
    const before = cropRect(initialCrop(wide), wide);
    const after = cropRect(zoomCrop(initialCrop(wide), wide, 2, 0.25, 0.75), wide);
    expect(after.left + 0.25 * after.side).toBe(before.left + 0.25 * before.side);
    expect(after.top + 0.75 * after.side).toBe(before.top + 0.75 * before.side);
  });

  it('uploads at most 512 and does not blow a small crop up', () => {
    expect(outputSide(initialCrop(wide), wide)).toBe(512);
    expect(outputSide({ x: 800, y: 400, zoom: 4 }, wide)).toBe(200);
  });
});

describe('circle without a photo', () => {
  it('takes the first letter of the name', () => {
    expect(avatarInitial('  олена К.')).toBe('О');
    expect(avatarInitial('«Авто Дім»')).toBe('А');
    expect(avatarInitial('')).toBe('');
  });

  it('builds the own name as the site shows it, never from the email', () => {
    expect(ownDisplayName({ first_name: ' Олег Іванович ', last_name: 'коваль' })).toBe('Олег К.');
    expect(ownDisplayName({ first_name: '', last_name: 'Коваль' })).toBe('');
  });

  it('gives one name one colour and different names different ones', () => {
    expect(avatarColour('Олег К.')).toBe(avatarColour(' Олег К. '));
    const used = new Set(['Олег К.', 'Ірина П.', 'Богдан', 'Петро М.', 'Авто Дім', 'Марія'].map(avatarColour));
    expect(used.size).toBeGreaterThan(2);
    for (const index of used) expect(index).toBeGreaterThanOrEqual(1);
    for (const index of used) expect(index).toBeLessThanOrEqual(AVATAR_COLOURS);
  });

  it('keeps the white letter readable on every colour', () => {
    const css = readFileSync('app/globals.css', 'utf8');
    const luminance = (hex: string) => [1, 3, 5]
      .map((at) => parseInt(hex.slice(at, at + 2), 16) / 255)
      .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
      .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
    const token = (name: string) => css.match(new RegExp(`--${name}: (#[0-9a-fA-F]{6});`))![1];
    const letter = luminance(token('avatar-foreground'));
    for (let i = 1; i <= AVATAR_COLOURS; i += 1) {
      expect((letter + 0.05) / (luminance(token(`avatar-${i}`)) + 0.05), `--avatar-${i}`).toBeGreaterThanOrEqual(4.5);
    }
  });
});
