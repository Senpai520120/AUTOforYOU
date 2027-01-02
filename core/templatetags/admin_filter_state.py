"""Which changelist filters start unfolded: a long list of them took half of the page."""
from django import template

register = template.Library()

FILTERS_OPEN = 2


@register.simple_tag
def mark_open_filters(changelist):
    """Sets ``is_open`` for templates/admin/filter.html: the first filters and every one with an active choice.

    What a person has folded or unfolded themselves is still restored by Django's filters.js.
    """
    for position, spec in enumerate(changelist.filter_specs):
        spec.is_open = position < FILTERS_OPEN or bool(spec.used_parameters)
    return ''
