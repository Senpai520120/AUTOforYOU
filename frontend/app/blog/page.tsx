import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import BlogCover from '@/components/content/BlogCover';
import JsonLd from '@/components/seo/JsonLd';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import ErrorState from '@/components/ui/ErrorState';
import { formatDateLong } from '@/lib/format';
import { breadcrumbLd } from '@/lib/jsonld';
import { BLOG_LABEL, HOME_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { fetchPaginated, pageHref, pageNumber, type SearchParams } from '@/lib/server-api';
import type { BlogCard, PaginatedResponse } from '@/lib/types';

// API data: without force-dynamic Next would prerender at build time, when the backend is unreachable.
export const dynamic = 'force-dynamic';

type Props = { searchParams: Promise<SearchParams> };

const load = (search: SearchParams) =>
  fetchPaginated<PaginatedResponse<BlogCard>>('/api/v1/content/blog/', search, ['page']);

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const search = await searchParams;
  const page = pageNumber(search);
  const { data } = await load(search);
  return buildMetadata({
    title: BLOG_LABEL,
    description: 'Статті AUTOforYOU про пригон авто з США та купівлю авто в Україні.',
    path: page > 1 ? `/blog?page=${page}` : '/blog',
    noindex: !data?.count,
  });
}

export default async function BlogPage({ searchParams }: Props) {
  const search = await searchParams;
  const { data, page } = await load(search);
  // Nothing published: the section does not exist. An API failure is not "no articles".
  if (data?.count === 0) notFound();
  const crumbs = [{ name: HOME_LABEL, path: '/' }, { name: BLOG_LABEL, path: '/blog' }];

  return (
    <div className="mx-auto max-w-3xl">
      <JsonLd data={breadcrumbLd(crumbs)} />
      <Breadcrumbs crumbs={crumbs} />
      <h1 className="mb-6 mt-4 text-2xl font-medium text-foreground">{BLOG_LABEL}</h1>
      {data === null ? <ErrorState error={null} /> : (
        <ul className="space-y-4">
          {data.results.map((post) => (
            <li key={post.slug} className="space-y-3 rounded-xl border border-border bg-card p-4">
              {post.cover && <BlogCover src={post.cover} />}
              <h2 className="text-lg font-medium text-balance">
                <Link href={`/blog/${post.slug}`} className="text-link underline underline-offset-4 hover:text-link/80">
                  {post.title}
                </Link>
              </h2>
              <time dateTime={post.published_at} className="block text-sm text-muted-foreground">
                {formatDateLong(post.published_at)}
              </time>
              <p className="text-card-foreground">{post.summary}</p>
            </li>
          ))}
        </ul>
      )}
      {data && (data.previous || data.next) && (
        <nav aria-label="Сторінки" className="mt-6 flex justify-between text-sm">
          {data.previous ? <Link href={pageHref('/blog', search, page - 1)} className="text-link underline">← Новіші</Link> : <span />}
          {data.next && <Link href={pageHref('/blog', search, page + 1)} className="text-link underline">Старіші →</Link>}
        </nav>
      )}
    </div>
  );
}
