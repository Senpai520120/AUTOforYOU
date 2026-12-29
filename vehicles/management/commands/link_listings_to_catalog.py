"""Links listings without a catalogue record by their text (8.1). Deletes nothing; unknown values are reported."""
from collections import Counter

from django.core.management.base import BaseCommand
from django.db.models import Q

from local_listings.models import LocalListing
from local_listings.search import refresh_search_keys
from vehicles.catalog import normalize_key, resolve_make, resolve_model


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Report only, no changes')

    def handle(self, *args, **options):
        linked, unknown, updated = 0, Counter(), []
        pending = LocalListing.objects.filter(Q(make_ref__isnull=True) | Q(model_ref__isnull=True)).order_by('pk')
        for pk, make_text, model_text, make_id in list(pending.values_list('pk', 'make', 'model', 'make_ref_id')):
            make = resolve_make(make_text)
            model = resolve_model(make_id or make, model_text)
            values = {}
            if make and not make_id:
                values.update(make_ref=make, make=make.name)
            if model:
                values.update(model_ref=model, model=model.name)
            if not model:
                unknown[(make_text, model_text)] += 1
            if values:
                linked += 1
                if not options['dry_run']:
                    LocalListing.objects.filter(pk=pk).update(**values)
                    updated.append(pk)
        refresh_search_keys(LocalListing.objects.filter(pk__in=updated))
        note = ' (dry-run, nothing written)' if options['dry_run'] else ''
        self.stdout.write(f'Linked listings: {linked}{note}')
        for (make_text, model_text), count in sorted(unknown.items()):
            self.stdout.write(f'Not recognized: «{make_text}» «{model_text}» - {count}')
        self._report_spellings()

    def _report_spellings(self):
        """Values differing only in case or spaces - candidates for a manual merge."""
        spellings = {}
        for make_text in LocalListing.objects.values_list('make', flat=True).distinct().order_by('make'):
            spellings.setdefault(normalize_key(make_text), []).append(make_text)
        for variants in spellings.values():
            if len(variants) > 1:
                self.stdout.write('Similar spellings: ' + ', '.join(f'«{v}»' for v in variants))
