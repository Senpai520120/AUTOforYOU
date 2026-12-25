import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import BlogBody from '@/components/content/BlogBody';
import BlogCover from '@/components/content/BlogCover';
import JsonLd from '@/components/seo/JsonLd';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import { findBlogPost } from '@/lib/content';
import { formatDateLong } from '@/lib/format';
import { articleLd, breadcrumbLd } from '@/lib/jsonld';
import { BLOG_LABEL, CALC_COST_LABEL, HOME_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';

// API data: without force-dynamic Next would prerender at build time, when the backend is unreachable.
export const dynamic = 'force-dynamic';

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const post = await findBlogPost(slug).catch(() => null);
  return buildMetadata({
    title: post?.title ?? BLOG_LABEL,
    description: post?.summary ?? BLOG_LABEL,
    path: `/blog/${slug}`,
    image: post?.cover ?? undefined,
    noindex: !post,
  });
}

export default async function BlogPostPage({ params }: Props) {
  const { slug } = await params;
  const post = await findBlogPost(slug);
  if (!post) notFound();
  const crumbs = [
    { name: HOME_LABEL, path: '/' }, { name: BLOG_LABEL, path: '/blog' },
    { name: post.title, path: `/blog/${post.slug}` },
  ];

  return (
    <article className="mx-auto max-w-3xl">
      <JsonLd data={[breadcrumbLd(crumbs), articleLd(post)]} />
      <Breadcrumbs crumbs={crumbs} />
      <header className="mb-6 mt-4 space-y-3">
        <h1 className="text-balance text-2xl font-medium text-foreground md:text-4xl">{post.title}</h1>
        <time dateTime={post.published_at} className="block text-sm text-muted-foreground">
          {formatDateLong(post.published_at)}
        </time>
        {post.cover && <BlogCover src={post.cover} priority />}
      </header>
      <BlogBody body={post.body} />
      <p className="mt-8 text-sm">
        <Link href="/calculator" className="text-link underline underline-offset-4 hover:text-link/80">{CALC_COST_LABEL}</Link>
      </p>
    </article>
  );
}
