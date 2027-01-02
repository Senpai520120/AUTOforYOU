"""Every registered admin opens, and none loads a large table into a drop-down."""

from django import forms
from django.contrib import admin
from django.contrib.admin.utils import get_fields_from_path
from django.contrib.admin.widgets import AutocompleteMixin
from django.test import RequestFactory, TestCase
from django.urls import reverse

from leads.models import Lead
from listings.models import Listing
from local_listings.models import City, LocalListing
from pricing.models import Calculation
from tests.factories import make_staff
from users.models import CustomUser
from vehicles.models import Vehicle, VehicleModel

# Tables that grow with the site: a drop-down or a sidebar filter would load all their rows.
LARGE_TABLES = (CustomUser, City, LocalListing, Listing, Vehicle, VehicleModel, Lead, Calculation)
# The legacy app «cars» is changed only by the owner's decision.
LEGACY_DROPDOWNS = {'cars.Car.owner'}


def _is_large(model) -> bool:
    return model is not None and issubclass(model, LARGE_TABLES)


def _url(model, page: str) -> str:
    return reverse(f'admin:{model._meta.app_label}_{model._meta.model_name}_{page}')


def _is_large_dropdown(field) -> bool:
    queryset = getattr(field, 'queryset', None)
    if queryset is None or not _is_large(queryset.model):
        return False
    widget = getattr(field.widget, 'widget', field.widget)  # the admin wraps it with the «add» links
    # A queryset narrowed by the admin (brokers among the users) is not the whole table.
    return (
        isinstance(widget, forms.Select)
        and not isinstance(widget, AutocompleteMixin)
        and not queryset.query.has_filters()
    )


class AdminPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_staff(superuser=True)

    def setUp(self):
        self.client.force_login(self.owner)
        self.request = RequestFactory().get('/')
        self.request.user = self.owner

    def test_changelists_search_and_add_pages_open(self):
        for model, model_admin in admin.site._registry.items():
            pages = [_url(model, 'changelist')]
            if model_admin.get_search_fields(self.request):
                pages.append(f"{_url(model, 'changelist')}?q=1")
            if model_admin.has_add_permission(self.request):
                pages.append(_url(model, 'add'))
            for page in pages:
                with self.subTest(page):
                    self.assertEqual(self.client.get(page, follow=True).status_code, 200)

    def test_no_form_lists_a_large_table_in_a_dropdown(self):
        for model, model_admin in admin.site._registry.items():
            # A read-only admin has no form fields at all.
            if not (model_admin.has_add_permission(self.request) or model_admin.has_change_permission(self.request)):
                continue
            forms_of_the_page = [(model_admin.get_form(self.request), None)]
            for inline in model_admin.get_inline_instances(self.request):
                formset = inline.get_formset(self.request)
                forms_of_the_page.append((formset.form, formset.fk.name))  # the parent is a hidden input
            for form, parent in forms_of_the_page:
                for name, field in form.base_fields.items():
                    if name == parent or f'{model._meta.label}.{name}' in LEGACY_DROPDOWNS:
                        continue
                    with self.subTest(f'{model._meta.label}.{name}'):
                        self.assertFalse(_is_large_dropdown(field))

    def test_no_sidebar_filter_lists_a_large_table(self):
        for model, model_admin in admin.site._registry.items():
            for entry in model_admin.get_list_filter(self.request):
                path = entry[0] if isinstance(entry, (list, tuple)) else entry
                if not isinstance(path, str):  # a filter class of the project names its own few choices
                    continue
                with self.subTest(f'{model._meta.label}: {path}'):
                    field = get_fields_from_path(model, path)[-1]
                    self.assertFalse(_is_large(field.related_model))
