import type { BrokerLeadDetail } from '@/lib/types';

/** Props shared by the card blocks: act shows the error or applies the server answer; false means it failed. */
export interface LeadToolProps {
  lead: BrokerLeadDetail;
  busy: boolean;
  act: (request: () => Promise<BrokerLeadDetail>) => Promise<boolean>;
}
