import Image, { type ImageProps } from 'next/image';
import { isLocalMediaUrl, mediaSrc } from '@/lib/media';

type Props = Omit<ImageProps, 'src'> & { src: string };

/** next/image for a photo that comes from the backend (see lib/media.ts). */
export default function MediaImage({ src, alt, unoptimized, ...props }: Props) {
  return <Image {...props} src={mediaSrc(src)} alt={alt} unoptimized={unoptimized || isLocalMediaUrl(src)} />;
}
