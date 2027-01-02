"""The actions of a changelist as buttons on the object page.

The buttons post to the model's own changelist, so permissions, checks and reason pages are the ones of the list.
"""
from django import template
from django.contrib import admin
from django.contrib.admin.utils import model_format_dict
from django.urls import reverse

register = template.Library()


@register.inclusion_tag('admin/object_actions.html', takes_context=True)
def object_action_buttons(context):
    request, obj = context['request'], context.get('original')
    if obj is None:  # an add page; on a popup Django gives no actions
        return {}
    opts = context['opts']
    model_admin = admin.site.get_model_admin(opts.model)
    if not model_admin.has_view_or_change_permission(request):
        return {}
    actions = model_admin.get_actions(request)
    actions.pop('delete_selected', None)  # the card has its own «Видалити»
    if hasattr(model_admin, 'object_actions'):
        actions = {name: actions[name] for name in model_admin.object_actions(request, obj) if name in actions}
    return {
        'buttons': [
            {'name': name, 'label': str(description) % model_format_dict(opts),
             'confirm': not getattr(func, 'has_own_page', False)}
            for name, (func, _, description) in actions.items()
        ],
        'url': reverse(f'admin:{opts.app_label}_{opts.model_name}_changelist'),
        'pk': obj.pk,
    }
