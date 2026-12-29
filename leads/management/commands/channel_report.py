"""Report of the Telegram channels pilot (9.57, M12): leads by channel for the window and the channel's
active listings.

Source — the existing lead attribution (2.14, `Lead.utm`): the mark `utm_source=tg_<channel>` from the
links for
subscribers. Only counters are output, no names, phones or texts. Visits from the channel are not stored
in the DB
(they are in analytics): the threshold "fewer than 50 visits in 14 days" is checked there by the owner.
Run: python manage.py channel_report [--days 14]
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Count
from django.utils import timezone

from leads.models import Lead
from local_listings.models import LocalListing

PREFIX = 'tg_'


class Command(BaseCommand):
    help = 'Leads from Telegram channels (utm_source=tg_<channel>) and active listings of the channel, counters only'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=14, help='Window in days (default 14)')

    def handle(self, *args, **options):
        days = max(1, options['days'])
        since = timezone.now() - timedelta(days=days)

        listings = {}
        for name in (LocalListing.objects.filter(status=LocalListing.Status.ACTIVE).exclude(source_channel='')
                     .values_list('source_channel', flat=True)):
            listings[name.lower()] = listings.get(name.lower(), 0) + 1

        leads = {}
        rows = (Lead.objects.filter(created_at__gte=since, utm__source__startswith=PREFIX)
                .values('utm__source').annotate(n=Count('pk')))
        for row in rows:
            channel = str(row['utm__source'])[len(PREFIX):].lower()
            leads[channel] = leads.get(channel, 0) + row['n']

        self.stdout.write(f'Channel report for {days} days: leads by utm_source=tg_<channel>, active listings of the channel.')
        channels = sorted(set(listings) | set(leads))
        if not channels:
            self.stdout.write('No listings with a channel and no leads with tg_* tags.')
            return
        for channel in channels:
            self.stdout.write(f'@{channel}: leads {leads.get(channel, 0)}, active listings {listings.get(channel, 0)}')
        self.stdout.write('Channel visits are in analytics (UTM); they are not in the DB.')
