import type { Metadata } from 'next';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import JsonLd from '@/components/seo/JsonLd';
import MetricClickZone from '@/components/home/MetricClickZone';
import FeedbackForm from '@/components/contacts/FeedbackForm';
import { getContacts, type ContactLine } from '@/lib/contacts';
import { getSiteSettings } from '@/lib/site-settings';
import { CONTACTS_LABEL, HOME_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { breadcrumbLd } from '@/lib/jsonld';

// Data comes from the API: without force-dynamic Next would prerender the page during the build.
export const dynamic = 'force-dynamic';

export const metadata: Metadata = buildMetadata({
  title: CONTACTS_LABEL,
  description: 'Напишіть AUTOforYOU через форму звернення; телефон, email, месенджери та реквізити.',
  path: '/contacts',
});

function Lines({ title, items }: { title: string; items: ContactLine[] }) {
  if (items.length === 0) return null;
  return (
    <section className="mt-6">
      <h2 className="mb-2 text-lg font-medium text-foreground">{title}</h2>
      <dl className="divide-y divide-border">
        {items.map(l => (
          <div key={l.label} className="py-2">
            <dt className="text-sm text-muted-foreground">{l.label}</dt>
            <dd className="wrap-anywhere text-foreground">
              {l.href
                ? <a href={l.href} className="inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80">{l.text}</a>
                : <span className="whitespace-pre-line">{l.text}</span>}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export default async function ContactsPage() {
  const { channels, requisites } = getContacts(await getSiteSettings());
  const crumbs = [{ name: HOME_LABEL, path: '/' }, { name: CONTACTS_LABEL, path: '/contacts' }];
  return (
    <div className="max-w-3xl mx-auto px-4 py-10" data-testid="contacts">
      <JsonLd data={breadcrumbLd(crumbs)} />
      <Breadcrumbs crumbs={crumbs} />
      <h1 className="text-2xl font-medium text-foreground mt-4">{CONTACTS_LABEL}</h1>
      <MetricClickZone metric="telegram_click">
        <Lines title="Зв'язатися з нами" items={channels.filter(l => l.href?.startsWith('https://t.me/'))} />
      </MetricClickZone>
      <Lines title="Телефон і email" items={channels.filter(l => !l.href?.startsWith('https://t.me/'))} />
      <Lines title="Реквізити" items={requisites} />
      <section className="mt-8">
        <h2 className="mb-3 text-lg font-medium text-foreground">Написати нам</h2>
        <FeedbackForm />
      </section>
    </div>
  );
}
