import PopularModels from '@/components/landing/PopularModels';
import type { LandingListItem } from '@/lib/types';

/**
 * «Схожі моделі» on the landing: the same block of links, with its own heading and testid. No models — no
 * block.
 */
export default function SimilarModels({ models }: { models: LandingListItem[] }) {
  return <PopularModels models={models} title="Схожі моделі" testId="similar-models" />;
}
