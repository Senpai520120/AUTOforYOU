import { jsonLdString, type JsonLd as JsonLdData } from '@/lib/jsonld';

/**
 * Structured data of the page (9.54). A server component: the markup is in the first HTML response.
 * The browser does not execute the type application/ld+json, so CSP script-src is not affected.
 */
export default function JsonLd({ data }: { data: JsonLdData | JsonLdData[] | null }) {
  if (!data) return null;
  const list = Array.isArray(data) ? data : [data];
  return (
    <>
      {list.map((item, i) => (
        <script key={i} type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdString(item) }} />
      ))}
    </>
  );
}
