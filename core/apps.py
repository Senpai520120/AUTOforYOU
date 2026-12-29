from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = 'core'

    def ready(self):
        from .client_address import count_by_visitor_address
        count_by_visitor_address()
