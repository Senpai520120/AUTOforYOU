/**
 * Profile photo: the rules of a chosen file, the crop arithmetic and the look without a photo.
 * Pure functions: the canvas and the pointers live in components/profile/AvatarCropDialog.tsx.
 */

/** The same minimum as AVATAR_MIN_SIDE of the server. */
export const AVATAR_MIN_SIDE = 200;
/** The side of the uploaded square, AVATAR_SIDE of the server. */
export const AVATAR_OUTPUT_SIDE = 512;
/** The chosen file is only cut in the browser, so a heavy phone photo is welcome. */
export const AVATAR_MAX_FILE_MB = 15;
export const AVATAR_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const MAX_ZOOM = 4;

export function avatarFileError(file: { type: string; size: number }): string | null {
  if (!AVATAR_TYPES.includes(file.type)) return 'Оберіть зображення JPEG, PNG або WebP.';
  if (file.size > AVATAR_MAX_FILE_MB * 1024 * 1024) return `Файл завеликий: максимум ${AVATAR_MAX_FILE_MB} МБ.`;
  return null;
}

export interface Size { width: number; height: number }

export function avatarSizeError({ width, height }: Size): string | null {
  if (Math.min(width, height) >= AVATAR_MIN_SIDE) return null;
  return `Зображення замале: потрібно щонайменше ${AVATAR_MIN_SIDE}×${AVATAR_MIN_SIDE} пікселів.`;
}

/** The chosen part of the picture: its centre in picture pixels and how far it is zoomed in. */
export interface Crop { x: number; y: number; zoom: number }

/** The crop never gets smaller than the server accepts. */
export function maxZoom({ width, height }: Size): number {
  return Math.max(1, Math.min(MAX_ZOOM, Math.min(width, height) / AVATAR_MIN_SIDE));
}

export function cropSide(crop: Crop, { width, height }: Size): number {
  return Math.min(width, height) / crop.zoom;
}

const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);

/** Keeps the zoom in its range and the square inside the picture. */
export function clampCrop(crop: Crop, image: Size): Crop {
  const zoom = clamp(crop.zoom, 1, maxZoom(image));
  const half = cropSide({ ...crop, zoom }, image) / 2;
  return { zoom, x: clamp(crop.x, half, image.width - half), y: clamp(crop.y, half, image.height - half) };
}

export function initialCrop({ width, height }: Size): Crop {
  return { x: width / 2, y: height / 2, zoom: 1 };
}

/** The picture follows the finger: a drag of (dx, dy) in a view `viewSide` wide moves the crop the other way. */
export function panCrop(crop: Crop, image: Size, dx: number, dy: number, viewSide: number): Crop {
  const scale = cropSide(crop, image) / viewSide;
  return clampCrop({ ...crop, x: crop.x - dx * scale, y: crop.y - dy * scale }, image);
}

/** Zooms so that the point under (u, v) of the view, both from 0 to 1, stays where it is. */
export function zoomCrop(crop: Crop, image: Size, zoom: number, u = 0.5, v = 0.5): Crop {
  const next = clamp(zoom, 1, maxZoom(image));
  const shift = cropSide(crop, image) - cropSide({ ...crop, zoom: next }, image);
  return clampCrop({ zoom: next, x: crop.x + (u - 0.5) * shift, y: crop.y + (v - 0.5) * shift }, image);
}

/** The square of the picture to draw, in its own pixels. */
export function cropRect(crop: Crop, image: Size): { left: number; top: number; side: number } {
  const side = cropSide(crop, image);
  return { left: crop.x - side / 2, top: crop.y - side / 2, side };
}

/** A small crop is not blown up: the server stores what there is. */
export function outputSide(crop: Crop, image: Size): number {
  return Math.min(AVATAR_OUTPUT_SIDE, Math.round(cropSide(crop, image)));
}

/** The name as others see it (users/display.py), so one's own circle has the same letter and colour. */
export function ownDisplayName(user: { first_name: string; last_name: string }): string {
  const [first] = user.first_name.trim().split(/\s+/);
  if (!first) return '';
  const [last] = user.last_name.trim().split(/\s+/);
  return last ? `${first} ${last[0].toUpperCase()}.` : first;
}

export function avatarInitial(name: string): string {
  return name.match(/[\p{L}\p{N}]/u)?.[0].toLocaleUpperCase('uk') ?? '';
}

/** The number of `--avatar-N` colours in globals.css. */
export const AVATAR_COLOURS = 10;

/** The same name gets the same colour everywhere. */
export function avatarColour(name: string): number {
  let hash = 0;
  for (const char of name.trim()) hash = (hash * 31 + char.codePointAt(0)!) >>> 0;
  return (hash % AVATAR_COLOURS) + 1;
}
