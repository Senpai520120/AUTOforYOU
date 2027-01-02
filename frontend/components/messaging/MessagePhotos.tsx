import { API_URL } from '@/lib/config';
import type { ChatPhoto } from '@/lib/types';

/**
 * 9.14: photos of a message. The files are private and come with the session cookie, so next/image (which fetches
 * them from the Next server, without it) cannot be used. A click opens the full photo over the
 * dialogue; the address stays a link for those who open it in a new tab on purpose.
 */
export default function MessagePhotos({ photos, author, onOpen }: {
  photos: ChatPhoto[];
  author: string;
  onOpen: (photo: ChatPhoto, opener: HTMLElement) => void;
}) {
  if (!photos.length) return null;
  return (
    <ul className="my-1 flex flex-wrap gap-2">
      {photos.map((photo, index) => (
        <li key={photo.id}>
          <a
            href={`${API_URL}${photo.url}`}
            onClick={e => {
              if (e.ctrlKey || e.metaKey || e.shiftKey) return;
              e.preventDefault();
              onOpen(photo, e.currentTarget);
            }}
            className="block cursor-zoom-in overflow-hidden rounded-lg border border-border bg-card focus-visible:outline-2 focus-visible:outline-ring"
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={`${API_URL}${photo.thumbnail_url}`}
              alt={`Фото ${index + 1} з ${photos.length} від ${author}, відкрити повністю`}
              width={112}
              height={112}
              className="size-28 object-cover"
            />
          </a>
        </li>
      ))}
    </ul>
  );
}
