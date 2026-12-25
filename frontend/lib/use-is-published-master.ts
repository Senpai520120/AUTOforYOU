import { useEffect, useState } from 'react';
import { servicesApi } from '@/api/services';

/** Only a published master may open free time; `null` until known. */
export function useIsPublishedMaster(enabled: boolean): boolean | null {
  const [published, setPublished] = useState<boolean | null>(null);
  useEffect(() => {
    if (!enabled) return;
    servicesApi.myProfile()
      .then(profile => setPublished(profile.status === 'published'))
      .catch(() => setPublished(false));
  }, [enabled]);
  return published;
}
