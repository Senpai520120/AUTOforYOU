from django.apps import AppConfig


class VehiclesConfig(AppConfig):
    name = 'vehicles'
    verbose_name = 'Автомобілі'

    def ready(self):
        from . import signals  # noqa: F401
