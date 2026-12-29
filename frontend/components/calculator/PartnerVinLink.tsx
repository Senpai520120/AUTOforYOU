'use client';
import { useEffect, useState } from 'react';
import { fetchSiteSettings } from '@/lib/site-settings-client';

/**
 * Partner link carVertical (task 3.2a). The address is given by the public /api/v1/site-settings/
 * (variable CARVERTICAL_PARTNER_URL in the backend .env): there is no domain in the code. Empty, an API error
 * or not https — no block. It is an ordinary link, no personal data is passed.
 */
export default function PartnerVinLink() {
  const [url, setUrl] = useState('');

  useEffect(() => {
    let alive = true;
    fetchSiteSettings()
      .then((s) => {
        const value = typeof s?.carvertical_partner_url === 'string' ? s.carvertical_partner_url : '';
        if (alive && value.startsWith('https://')) setUrl(value);
      })
      .catch(() => { /* without settings the link is simply not shown */ });
    return () => { alive = false; };
  }, []);

  if (!url) return null;
  return (
    <p data-testid="partner-vin-link" className="mt-6 text-sm text-card-foreground">
      <a href={url} target="_blank" rel="sponsored noopener noreferrer"
         className="text-link underline underline-offset-4 hover:text-link/80">
        Перевірити авто за VIN (carVertical)
      </a>{' '}
      <span className="text-xs text-muted-foreground">партнерське посилання</span>
    </p>
  );
}
