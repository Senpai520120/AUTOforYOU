"""9.28: the «check in the register» block of a moderator's ad card."""
from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import redirect
from django.urls import path, reverse

from .registry_check import panel, run_check

_PERMISSION = 'local_listings.moderate_locallisting'


class RegistryCheckMixin:
    change_form_template = 'admin/local_listings/registry_check_change_form.html'

    def _registry_url_name(self):
        return f'{self.opts.app_label}_{self.opts.model_name}_registry_check'

    def get_urls(self):
        view = self.admin_site.admin_view(self.registry_check_view)  # staff only, CSRF checked
        return [path('<path:object_id>/registry-check/', view, name=self._registry_url_name()), *super().get_urls()]

    def registry_check_view(self, request, object_id):
        if not request.user.has_perm(_PERMISSION):
            raise PermissionDenied
        if request.method != 'POST':  # the API is paid: never on following a link
            return HttpResponseNotAllowed(['POST'])
        listing = self.get_object(request, unquote(object_id))
        if listing is None:
            raise Http404
        if not self.has_view_permission(request, listing):
            raise PermissionDenied
        level, text = run_check(listing, request.user)
        self.message_user(request, text, level)
        return redirect(reverse(f'admin:{self.opts.app_label}_{self.opts.model_name}_change', args=[listing.pk]))

    def render_change_form(self, request, context, add=False, change=False, form_url='', obj=None):
        if obj is not None and request.user.has_perm(_PERMISSION):
            url = reverse(f'admin:{self._registry_url_name()}', args=[obj.pk])
            context['registry_check'] = {**panel(obj), 'url': url}
        return super().render_change_form(request, context, add, change, form_url, obj)
