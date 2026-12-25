import { serverFind, serverGet } from '@/lib/server-api';
import type {
  ArticleData, BlogArticle, BlogCard, FaqEntry, HowItWorksData, ImportCaseRow, PaginatedResponse, ServicePriceRow,
} from '@/lib/types';

/** «Як працює пригон» + FAQ (задача 2.13). null — API недоступне. */
export async function getHowItWorks(revalidate = 60): Promise<HowItWorksData | null> {
  return serverGet<HowItWorksData>('/api/v1/content/how-it-works/', revalidate);
}

/** FAQ для сторінки калькулятора. null — API недоступне. */
export async function getCalculatorFaq(revalidate = 60): Promise<FaqEntry[] | null> {
  const data = await serverGet<{ faq: FaqEntry[] }>('/api/v1/content/faq/?place=calculator', revalidate);
  return data ? data.faq : null;
}

/** Чи опубліковано сторінку; збій API = «ні» (посилання в підвалі й sitemap не з'являються). */
export async function isHowItWorksPublished(revalidate = 60): Promise<boolean> {
  return (await getHowItWorks(revalidate))?.published === true;
}

// `find…` is for the page itself and throws when the API is down; `get…` is for links, the sitemap and metadata,
// where an outage only means «not shown».

/** Explainer page of the admin. null: not published. */
export async function findArticle(slug: 'customs', revalidate = 60): Promise<ArticleData | null> {
  return serverFind<ArticleData>(`/api/v1/content/articles/${slug}/`, revalidate);
}
export const getArticle = (slug: 'customs', revalidate?: number) => findArticle(slug, revalidate).catch(() => null);

/** Rows of the open price list; empty when nothing is published. */
export async function findPrices(revalidate = 60): Promise<ServicePriceRow[]> {
  return (await serverFind<{ results: ServicePriceRow[] }>('/api/v1/content/prices/', revalidate))?.results ?? [];
}
export const getPrices = (revalidate?: number) => findPrices(revalidate).catch(() => []);

/** Published «plan versus fact» cases; empty when there are none. */
export async function findCases(revalidate = 60): Promise<ImportCaseRow[]> {
  return (await serverFind<{ results: ImportCaseRow[] }>('/api/v1/content/cases/', revalidate))?.results ?? [];
}
export const getCases = (revalidate?: number) => findCases(revalidate).catch(() => []);

/** Whether the blog has a published article; an API failure means no (no links then). */
export async function hasBlogPosts(revalidate = 60): Promise<boolean> {
  return ((await serverGet<PaginatedResponse<BlogCard>>('/api/v1/content/blog/', revalidate))?.count ?? 0) > 0;
}

/** A published article. null: there is none; throws when the API is down. */
export async function findBlogPost(slug: string, revalidate = 60): Promise<BlogArticle | null> {
  // The slug comes from the address bar and goes into the API path.
  if (!/^[-\w]+$/.test(slug)) return null;
  return serverFind<BlogArticle>(`/api/v1/content/blog/${slug}/`, revalidate);
}
