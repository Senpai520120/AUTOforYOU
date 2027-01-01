"""The page of the second sign-in step. Access rules and the code itself are in core/admin_code.py."""
import logging

from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from . import admin_code
from .admin_code import CheckResult, SendResult
from .throttles import cache_errors

logger = logging.getLogger(__name__)
CACHE_DOWN_MESSAGE = ('Перевірка коду тимчасово недоступна, тому вхід закрито. Спробуйте за кілька хвилин; якщо не '
                      'минає, перевірте Redis на сервері (docs/RUNBOOK.md).')

# Result of sending -> (what went well, what went wrong).
SEND_MESSAGES = {
    SendResult.SENT: ('Код надіслано. Перевірте пошту, також теку «Спам».', ''),
    SendResult.NO_EMAIL: ('', 'В акаунта немає email, тому код надіслати нікуди. Вхід закрито: попросіть іншого '
                              'адміністратора вказати email або отримайте код командою на сервері (docs/RUNBOOK.md).'),
    SendResult.NO_MAIL: ('', 'Пошта на сервері не налаштована, тому код надіслати нікуди. Вхід закрито: налаштуйте '
                             'SMTP у .env або отримайте код командою на сервері (docs/RUNBOOK.md).'),
    SendResult.TOO_SOON: ('', 'Лист щойно надсилали. Новий можна надіслати через хвилину.'),
    SendResult.HOUR_LIMIT: ('', 'Забагато листів за годину. Спробуйте пізніше.'),
    SendResult.FAILED: ('', 'Не вдалося надіслати лист. Натисніть «Надіслати код ще раз».'),
}
CHECK_MESSAGES = {
    CheckResult.WRONG: 'Неправильний код. Перевірте цифри з останнього листа.',
    CheckResult.NO_CODE: 'Код більше не діє. Надішліть новий.',
    CheckResult.SPENT: 'Забагато неправильних спроб. Цей код скасовано, надішліть новий.',
    CheckResult.BLOCKED: 'Забагато неправильних спроб. Спробуйте за годину.',
}


def code_page(site, request):
    if not site.has_permission(request):
        return redirect_to_login(request.get_full_path(), reverse('admin:login', current_app=site.name))
    target = _safe_next(site, request)
    if not admin_code.needs_code(request):
        return HttpResponseRedirect(target)
    notice = error = ''
    unavailable = False
    try:
        if request.method == 'POST' and 'resend' in request.POST:
            notice, error = SEND_MESSAGES[admin_code.send_code(request.user)]
        elif request.method == 'POST':
            code = ''.join(request.POST.get('code', '').split())
            if not code:
                error = 'Введіть код із листа.'
            else:
                result = admin_code.check_code(request.user, code)
                if result is CheckResult.OK:
                    admin_code.mark_passed(request)
                    return HttpResponseRedirect(target)
                error = CHECK_MESSAGES[result]
        elif not admin_code.has_pending_code(request.user):
            # A pending code (sent earlier or issued by the server command) is not replaced by opening the page.
            notice, error = SEND_MESSAGES[admin_code.send_code(request.user)]
    except cache_errors() as exc:  # no code and no limits without the cache: stay closed, but say why
        logger.warning('admin code unavailable: %s', type(exc).__name__)
        error, unavailable = CACHE_DOWN_MESSAGE, True
    context = {
        **site.each_context(request), 'title': 'Код із листа', 'subtitle': None, 'next': target,
        'masked_email': _mask(request.user.email), 'notice': notice, 'error': error, 'unavailable': unavailable,
    }
    return TemplateResponse(request, 'admin/email_code.html', context, status=503 if unavailable else 200)


def _safe_next(site, request) -> str:
    target = request.POST.get('next') or request.GET.get('next') or ''
    index = reverse('admin:index', current_app=site.name)
    own_page = reverse('admin:code', current_app=site.name)
    allowed = url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return target if allowed and not target.startswith(own_page) else index


def _mask(email) -> str:
    if not email:
        return ''
    local, _, domain = email.partition('@')
    return f'{local[:1]}•••@{domain}'
