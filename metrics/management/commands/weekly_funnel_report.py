from django.core.management.base import BaseCommand, CommandError

from metrics.reports import build_report, dispatch_report


class Command(BaseCommand):
    help = 'Funnel report for the last full days: counters only, no personal data (9.50).'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=7, help='How many full days, including yesterday')
        parser.add_argument('--dry-run', action='store_true', help='Show the text and send nothing')

    def handle(self, *args, days, dry_run, **options):
        if days < 1:
            raise CommandError('--days must be at least 1')
        text = build_report(days)
        self.stdout.write(text)
        if dry_run:
            return
        channels = dispatch_report(text)
        if not channels:
            raise CommandError('Report not sent: set FUNNEL_REPORT_CHAT_ID or FUNNEL_REPORT_EMAIL')
        self.stdout.write(f"Queued: {', '.join(channels)}")
