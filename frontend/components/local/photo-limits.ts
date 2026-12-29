/**
 * Check of photos before sending against the limits from GET /api/v1/local/config/ (task 4.2, 10-S6, 10-C2).
 * There is no hard-coded count or size: the server sets the values (.env).
 */
import { LocalConfig } from '@/lib/types';

export interface PhotoCheck {
  accepted: File[];
  error: string;
}

const EXT: Record<string, string> = { 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp' };

export function allowedHuman(config: LocalConfig): string {
  return config.allowed_types.map(t => EXT[t] ?? t.replace('image/', '')).join('/');
}

export function photoHint(config: LocalConfig, count: number): string {
  const min = config.min_photos ? ` · мінімум ${config.min_photos}` : '';
  return `${count}/${config.max_photos}${min} · ${allowedHuman(config)} · до ${config.photo_max_size_mb} МБ`;
}

/** 8.4: text if a photo is below the minimum (null — enough). */
export function minPhotosError(config: LocalConfig, count: number): string | null {
  const min = config.min_photos ?? 0;
  return min > 0 && count < min ? `Додайте щонайменше ${min} фото` : null;
}

/** Selects suitable files; unsuitable ones are not sent, the reason is in `error`. */
export function checkPhotos(files: File[], config: LocalConfig, alreadyCount: number): PhotoCheck {
  const errors: string[] = [];
  const accepted: File[] = [];
  const maxBytes = config.photo_max_size_mb * 1024 * 1024;
  for (const f of files) {
    if (!config.allowed_types.includes(f.type)) {
      errors.push(`«${f.name}»: непідтримуваний формат (лише ${allowedHuman(config)}).`);
    } else if (f.size > maxBytes) {
      errors.push(`«${f.name}»: файл більший за ${config.photo_max_size_mb} МБ.`);
    } else {
      accepted.push(f);
    }
  }
  const room = Math.max(0, config.max_photos - alreadyCount);
  if (accepted.length > room) {
    errors.push(`Можна додати не більше ${config.max_photos} фото.`);
    accepted.splice(room);
  }
  return { accepted, error: errors.join(' ') };
}
