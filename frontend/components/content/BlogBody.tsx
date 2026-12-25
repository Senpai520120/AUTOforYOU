import Link from 'next/link';
import { parseBlogText, type Inline } from '@/lib/blog-text';

const LINK_CLASS = 'text-link underline underline-offset-4 hover:text-link/80';

function Text({ parts }: { parts: Inline[] }) {
  return parts.map((part, i) => {
    if (typeof part === 'string') return part;
    return part.href.startsWith('/')
      ? <Link key={i} href={part.href} className={LINK_CLASS}>{part.text}</Link>
      : <a key={i} href={part.href} rel="noopener noreferrer" className={LINK_CLASS}>{part.text}</a>;
  });
}

export default function BlogBody({ body }: { body: string }) {
  return (
    <div data-testid="blog-body" className="space-y-4 text-foreground wrap-break-word">
      {parseBlogText(body).map((block, i) => {
        switch (block.type) {
          case 'h2':
            return <h2 key={i} className="pt-4 text-xl font-medium text-balance"><Text parts={block.content} /></h2>;
          case 'h3':
            return <h3 key={i} className="pt-2 text-lg font-medium text-balance"><Text parts={block.content} /></h3>;
          case 'p':
            return <p key={i} className="whitespace-pre-line"><Text parts={block.content} /></p>;
          default: {
            const List = block.type;
            return (
              <List key={i} className={`space-y-1 pl-6 ${List === 'ul' ? 'list-disc' : 'list-decimal'}`}>
                {block.items.map((item, n) => <li key={n}><Text parts={item} /></li>)}
              </List>
            );
          }
        }
      })}
    </div>
  );
}
