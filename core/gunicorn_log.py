"""Gunicorn access log without the secrets of the path (--logger-class in docker/entrypoint.sh).

Imported only by gunicorn: it does not run on Windows.
"""
from gunicorn.glogging import Logger

from core.logging_filters import scrub


class ScrubbedAccessLogger(Logger):
    def atoms(self, *args, **kwargs):
        atoms = super().atoms(*args, **kwargs)
        # The one-click unsubscribe token sits in the path and never expires.
        atoms['U'] = scrub(atoms['U'])
        return atoms
