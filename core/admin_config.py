from django.contrib.admin.apps import AdminConfig


class AutoforyouAdminConfig(AdminConfig):
    """Replaces 'django.contrib.admin' so that every existing `admin.site.register` lands on the project's site.

    Kept apart from apps modules: Django would otherwise pick it up as the config of the `core` app.
    """

    default_site = 'core.admin_site.AutoforyouAdminSite'
