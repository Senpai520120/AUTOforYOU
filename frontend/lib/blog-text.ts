/**
 * The plain format of a blog article (9.31): paragraphs, "##"/"###" subheadings, lists and [text](address) links.
 * Pure module without HTML: everything it does not recognise stays text, which React escapes.
 */
export type Inline = string | { text: string; href: string };

export type Block =
  | { type: 'h2' | 'h3' | 'p'; content: Inline[] }
  | { type: 'ul' | 'ol'; items: Inline[][] };

/** http(s) or a path of this site; `//host` and `/\host` lead to another site. */
const SAFE_HREF = /^(https?:\/\/|\/(?![/\\]))/i;
const LINK = /\[([^\[\]]+)\]\(([^()\s]+)\)/g;

export function parseInline(text: string): Inline[] {
  const parts: Inline[] = [];
  let done = 0;
  for (const match of text.matchAll(LINK)) {
    const [whole, label, href] = match;
    if (!SAFE_HREF.test(href)) continue;
    if (match.index > done) parts.push(text.slice(done, match.index));
    parts.push({ text: label, href });
    done = match.index + whole.length;
  }
  if (done < text.length) parts.push(text.slice(done));
  return parts;
}

const HEADING = /^(##|###)\s+(.+)$/;
const BULLET = /^-\s+(.+)$/;
const NUMBERED = /^\d+\.\s+(.+)$/;

export function parseBlogText(body: string): Block[] {
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  let list: { type: 'ul' | 'ol'; items: Inline[][] } | null = null;
  const flush = () => {
    if (paragraph.length) blocks.push({ type: 'p', content: parseInline(paragraph.join('\n')) });
    if (list) blocks.push(list);
    paragraph = [];
    list = null;
  };

  for (const line of body.split('\n').map((l) => l.trim())) {
    const heading = HEADING.exec(line);
    const bullet = BULLET.exec(line);
    const item = bullet ?? NUMBERED.exec(line);
    if (!line) {
      flush();
    } else if (heading) {
      flush();
      blocks.push({ type: heading[1] === '##' ? 'h2' : 'h3', content: parseInline(heading[2]) });
    } else if (item) {
      const type = bullet ? 'ul' : 'ol';
      if (paragraph.length || (list && list.type !== type)) flush();
      list ??= { type, items: [] };
      list.items.push(parseInline(item[1]));
    } else {
      if (list) flush();
      paragraph.push(line);
    }
  }
  flush();
  return blocks;
}
