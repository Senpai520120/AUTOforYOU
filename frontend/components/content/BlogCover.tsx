import MediaImage from '@/components/ui/MediaImage';

/** Cover of a blog article in a fixed frame, so the page does not jump while it loads. */
export default function BlogCover({ src, priority = false }: { src: string; priority?: boolean }) {
  return (
    <div className="relative aspect-video overflow-hidden rounded-xl bg-muted">
      {/* Decorative: the title stands next to it. */}
      <MediaImage
        src={src}
        alt=""
        fill
        sizes="(max-width: 768px) 100vw, 768px"
        className="object-cover"
        {...(priority ? { loading: 'eager', fetchPriority: 'high' } as const : {})}
      />
    </div>
  );
}
