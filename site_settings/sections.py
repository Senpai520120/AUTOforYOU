"""Pausing a section of the site from the admin and bringing it back (9.36). The caller checks who may do it."""
from django.db import transaction

from audit.models import AuditAction
from audit.services import log_action
from core import switches

from .models import SectionPause


class ClosedByEnvironment(Exception):
    """The environment keeps the section off: there is nothing to pause, and the admin cannot open it."""


@transaction.atomic
def pause_section(flag: str, actor, reason: str, request=None) -> bool:
    """False if it is paused already; then nothing is written."""
    if not switches.allowed_by_environment(flag):
        raise ClosedByEnvironment(flag)
    pause, created = SectionPause.objects.get_or_create(flag=flag, defaults={'reason': reason})
    if created:
        _record(actor, AuditAction.SECTION_PAUSE, pause, reason, request)
    return created


@transaction.atomic
def resume_section(flag: str, actor, reason: str, request=None) -> bool:
    """Removes the pause only: whether the section works then is up to the environment. False if it was not paused."""
    deleted, _ = SectionPause.objects.filter(flag=flag).delete()
    if deleted:
        _record(actor, AuditAction.SECTION_RESUME, SectionPause(flag=flag), reason, request)
    return bool(deleted)


def _record(actor, action: str, pause: SectionPause, reason: str, request) -> None:
    paused = action == AuditAction.SECTION_PAUSE
    log_action(actor, action, pause, reason=reason, request=request,
               before={'paused': not paused}, after={'paused': paused})
    transaction.on_commit(switches.refresh)
