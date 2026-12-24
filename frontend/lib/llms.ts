/**
 * Text of /llms.txt (task 12.5): what the service is and where its public answers live. Only published
 * content, no personal data. Pure module: covered by e2e/seo.spec.ts without a browser.
 */
export interface LlmsInput {
  siteUrl: string;
  apiUrl: string;
  landings: { slug: string; make: string; model: string }[];
  howItWorks: boolean;
  faq: { question: string; answer: string }[];
  customsTitle: string | null;
  /** The OpenAPI schema is listed only when the owner made it public (API_DOCS_PUBLIC). */
  apiDocsPublic: boolean;
}

const oneLine = (text: string) => text.replace(/\s+/g, ' ').trim();

export function buildLlmsTxt(i: LlmsInput): string {
  const site = i.siteUrl.replace(/\/+$/, '');
  const api = i.apiUrl.replace(/\/+$/, '');
  const link = (title: string, path: string) => `- [${oneLine(title)}](${site}${path})`;
  const section = (title: string, lines: string[]) => (lines.length ? [`## ${title}`, '', ...lines, ''] : []);

  return [
    '# AUTOforYOU',
    '',
    '> Орієнтовний розрахунок вартості пригону авто з аукціонів США в Україну «під ключ». '
      + 'Послугу пригону надає партнер, а не AUTOforYOU. Усі суми орієнтовні.',
    '',
    ...section('Калькулятор', [
      link('Калькулятор вартості', '/calculator'),
      `- Розрахунок за посиланням (JSON, is_estimate): ${api}/api/v1/pricing/calculate/`
        + '?auction_price_usd=8000&fuel_type=petrol&engine_cc=2000&vehicle_year=2020 '
        + '(підставте свої значення; для electric - battery_capacity_kwh, для дизельного hybrid і phev - hybrid_engine=diesel)',
      ...(i.apiDocsPublic ? [`- Опис API (OpenAPI): ${api}/api/schema/`] : []),
    ]),
    ...section('Пригон авто з США', i.landings.length ? [
      link('Усі моделі', '/prigon'),
      ...i.landings.map((l) => link(`${l.make} ${l.model}`, `/prigon/${l.slug}`)),
    ] : []),
    ...section('Як це працює', [
      ...(i.howItWorks ? [link('Як працює пригон', '/how-it-works')] : []),
      ...(i.customsTitle ? [link(i.customsTitle, '/customs')] : []),
    ]),
    ...section('Часті питання', i.faq.map((f) => `- ${oneLine(f.question)} ${oneLine(f.answer)}`)),
    ...section('Умови', [
      link('Умови користування', '/terms'),
      link('Правила', '/rules'),
      link('Повернення коштів', '/refund'),
      link('Конфіденційність', '/privacy'),
    ]),
  ].join('\n');
}
