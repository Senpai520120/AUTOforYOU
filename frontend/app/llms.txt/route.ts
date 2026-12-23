import { API_URL } from '@/lib/config';
import { getArticle, getHowItWorks } from '@/lib/content';
import { getLandingList } from '@/lib/landings';
import { buildLlmsTxt } from '@/lib/llms';
import { SITE_URL } from '@/lib/site';

// Built from API data at request time: at build time the backend is unreachable.
export const dynamic = 'force-dynamic';

export async function GET() {
  const [landings, howItWorks, customs] = await Promise.all([
    getLandingList(), getHowItWorks(), getArticle('customs'),
  ]);
  const body = buildLlmsTxt({
    siteUrl: SITE_URL,
    apiUrl: API_URL,
    landings: landings ?? [],
    howItWorks: howItWorks?.published === true,
    faq: howItWorks?.published ? howItWorks.faq : [],
    customsTitle: customs?.title ?? null,
    apiDocsPublic: ['true', '1', 'yes'].includes((process.env.API_DOCS_PUBLIC ?? '').toLowerCase()),
  });
  return new Response(body, { headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
}
