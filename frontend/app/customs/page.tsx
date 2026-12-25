import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import Link from 'next/link';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import JsonLd from '@/components/seo/JsonLd';
import { findArticle, getArticle } from '@/lib/content';
import { CALC_COST_LABEL, HOME_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { breadcrumbLd } from '@/lib/jsonld';

// API data: without force-dynamic Next would prerender at build time, when the backend is unreachable.
export const dynamic = 'force-dynamic';

export async function generateMetadata(): Promise<Metadata> {
  const article = await getArticle('customs');
  return buildMetadata({
    title: article?.title ?? CALC_COST_LABEL,
    description: (article?.body ?? CALC_COST_LABEL).slice(0, 160),
    path: '/customs',
    noindex: !article,
  });
}

export default async function CustomsPage() {
  const article = await findArticle('customs');
  if (!article) notFound();
  const crumbs = [{ name: HOME_LABEL, path: '/' }, { name: article.title, path: '/customs' }];
  const paragraphs = article.body.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
  return (
    <div className="max-w-3xl mx-auto">
      <JsonLd data={breadcrumbLd(crumbs)} />
      <Breadcrumbs crumbs={crumbs} />
      <h1 className="text-balance text-2xl font-medium text-foreground mt-4 mb-6">{article.title}</h1>
      <div data-testid="article-body" className="space-y-4 text-foreground">
        {paragraphs.map((p, i) => <p key={i} className="whitespace-pre-line">{p}</p>)}
      </div>
      <p className="mt-8 text-sm">
        <Link href="/calculator" className="text-link underline underline-offset-4 hover:text-link/80" data-testid="customs-link-calculator">
          {CALC_COST_LABEL}
        </Link>
      </p>
    </div>
  );
}
