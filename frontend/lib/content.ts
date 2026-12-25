import { serverGet } from '@/lib/server-api';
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

/** Explainer page of the admin. null: not published or the API is down. */
export async function getArticle(slug: 'customs', revalidate = 60): Promise<ArticleData | null> {
  return serverGet<ArticleData>(`/api/v1/content/articles/${slug}/`, revalidate);
}

/** Rows of the open price list; empty when nothing is published or the API is down. */
export async function getPrices(revalidate = 60): Promise<ServicePriceRow[]> {
  return (await serverGet<{ results: ServicePriceRow[] }>('/api/v1/content/prices/', revalidate))?.results ?? [];
}

/** Published «plan versus fact» cases; empty when there are none or the API is down. */
export async function getCases(revalidate = 60): Promise<ImportCaseRow[]> {
  return (await serverGet<{ results: ImportCaseRow[] }>('/api/v1/content/cases/', revalidate))?.results ?? [];
}

/** Whether the blog has a published article; an API failure means no (no links then). */
export async function hasBlogPosts(revalidate = 60): Promise<boolean> {
  return ((await serverGet<PaginatedResponse<BlogCard>>('/api/v1/content/blog/', revalidate))?.count ?? 0) > 0;
}

/** A published article. null: there is none or the API is down. */
export async function getBlogPost(slug: string, revalidate = 60): Promise<BlogArticle | null> {
  // The slug comes from the address bar and goes into the API path.
  if (!/^[-\w]+$/.test(slug)) return null;
  return serverGet<BlogArticle>(`/api/v1/content/blog/${slug}/`, revalidate);
}
