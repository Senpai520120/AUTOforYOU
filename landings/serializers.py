from rest_framework import serializers

from content.models import has_draft_marker

from .models import ModelLandingPage
from .services import cached_price_table

DEFAULT_H1 = 'Пригон {title} з США — ціна під ключ'

# The public response does not include the rate grid or tariff ids (rates_snapshot) — they stay in the lead
# snapshot.
CALCULATION_FIELDS = (
    'is_estimate', 'is_demo', 'rules_confirmed', 'rates_valid_from', 'rates_date', 'fees_checked_on', 'fees_stale', 'exclusions', 'currency', 'local_currency',
    'usd_to_uah', 'exchange_rate_date',
    'exchange_rate_stale', 'exchange_rate_warning', 'total_usd', 'total_usd_full', 'total_uah', 'breakdown', 'applied_rates', 'inputs',
)


def landing_h1(page: ModelLandingPage) -> str:
    return page.h1 or DEFAULT_H1.format(title=page.title)


class LandingListSerializer(serializers.Serializer):
    """List item: slug, make, model, total, rates date, updated_at. calc is the ready calculation of the page."""

    def to_representation(self, pair):
        page, calc = pair
        return {
            'slug': page.slug, 'make': page.make, 'model': page.model,
            'total_usd': calc['total_usd'], 'total_usd_full': calc.get('total_usd_full') or calc['total_usd'], 'total_uah': calc['total_uah'],
            'is_estimate': True, 'is_demo': calc['is_demo'], 'rates_valid_from': calc['rates_valid_from'],
            'is_home_example': page.is_home_example,
            'updated_at': page.updated_at,
        }


class LandingDetailSerializer(serializers.Serializer):
    def to_representation(self, pair):
        page, calc = pair
        data = {
            'slug': page.slug, 'make': page.make, 'model': page.model,
            'year_from': page.year_from, 'year_to': page.year_to,
            'h1': landing_h1(page), 'intro': page.intro, 'description': page.description,
            'included_text': page.included_text, 'typical_term_text': page.typical_term_text,
            'meta_title': page.meta_title, 'meta_description': page.meta_description,
            'updated_at': serializers.DateTimeField().to_representation(page.updated_at),
            'calculation': {k: calc.get(k, calc['total_usd'] if k == 'total_usd_full' else None) for k in CALCULATION_FIELDS},
        }
        # Empty values are not returned: the key is absent.
        if page.fuel_type:
            data['fuel_type'] = page.get_fuel_type_display()
        if page.engine_cc:
            data['engine_cc'] = page.engine_cc
        if page.battery_capacity_kwh:
            data['battery_capacity_kwh'] = str(page.battery_capacity_kwh)
        if page.generation:
            data['generation'] = page.generation
        table = cached_price_table(page)
        if table:
            data['price_table'] = table
        faq = [{'question': i.question, 'answer': i.answer} for i in page.faq_items.filter(is_active=True)
               if not has_draft_marker(i.question, i.answer)]
        if faq:
            data['faq'] = faq
        return data


class SelectionListSerializer(serializers.Serializer):
    """Takes a (selection, models) pair; updated_at is the latest of the page and its models (for the sitemap)."""

    def to_representation(self, pair):
        selection, models = pair
        updated = max([selection.updated_at, *(page.updated_at for page, _ in models)])
        return {
            'slug': selection.slug, 'kind': selection.kind, 'title': selection.title,
            'updated_at': serializers.DateTimeField().to_representation(updated),
        }


class SelectionDetailSerializer(SelectionListSerializer):
    def to_representation(self, pair):
        selection, models = pair
        return {
            **super().to_representation(pair),
            'intro': selection.intro,
            'max_total_usd': None if selection.max_total_usd is None else str(selection.max_total_usd),
            'results': LandingListSerializer(models, many=True).data,
        }


class AdLandingSerializer(serializers.Serializer):
    """Takes get_ad_page(): no `price` key without a linked model page that has a calculation."""

    def to_representation(self, pair):
        page, priced = pair
        data = {'slug': page.slug, 'title': page.title, 'subtitle': page.subtitle, 'benefits': page.benefit_list}
        if priced:
            model_page, calc = priced
            data['price'] = {
                'vehicle': model_page.title,
                'year': model_page.calc_year,
                'total_usd': calc.get('total_usd_full') or calc['total_usd'],
                'total_uah': calc['total_uah'],
                'is_estimate': True,
                'is_demo': calc['is_demo'],
                'rates_valid_from': calc['rates_valid_from'],
                'exclusions': calc['exclusions'],
            }
        return data
