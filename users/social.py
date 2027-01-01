"""Sign-in through Google and Telegram (9.68): OpenID Connect, authorization code + PKCE.

The provider only says who the person is; ban, deletion and roles stay here (users/oidc.py, shared checks).
An account is found by (provider, subject). Google may also link an account by email, but only when it owns
the address (google_owns_address), we have confirmed it too and the account has no password and is not
privileged. Telegram gives no email: it opens only an account that connected it in the cabinet or was created
through it without an address (9.94). A chat linked to the bot is for notifications and is not a way to sign in.

Nothing the provider sends (tokens, subject, email) is stored in logs; tokens are not stored at all.
"""

import logging
from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, models, transaction

from audit.models import AuditAction
from audit.services import log_action
from core.links import site_url
from core.switches import is_on

from . import oidc
from .emails import send_sign_in_method_notice, send_sign_in_methods_removed
from .models import ExternalIdentity, IdentityProvider, UserSession
from .sessions import SESSION_ID_CLAIM, is_ended

logger = logging.getLogger(__name__)


class RemovalReason(models.TextChoices):
    """Why every external sign-in was removed at once; the letter to the owner says it."""

    PASSWORD_RESET = 'password_reset'  # noqa: S105 - a reason code, not a password
    PASSWORD_CHANGE = 'password_change'  # noqa: S105 - a reason code, not a password
    PASSWORD_BY_SUPPORT = 'password_by_support'  # noqa: S105 - a reason code, not a password
    NEW_RIGHTS = 'new_rights'


@dataclass(frozen=True)
class Provider:
    enabled_setting: str
    client_id_setting: str
    client_secret_setting: str
    auth_url: str
    token_url: str
    jwks_url: str
    issuers: tuple
    scope: str
    extra_params: tuple = ()


PROVIDERS = {
    IdentityProvider.GOOGLE: Provider(
        'GOOGLE_LOGIN_ENABLED',
        'GOOGLE_CLIENT_ID',
        'GOOGLE_CLIENT_SECRET',
        'https://accounts.google.com/o/oauth2/v2/auth',
        'https://oauth2.googleapis.com/token',
        'https://www.googleapis.com/oauth2/v3/certs',
        # Google documents both spellings of its issuer.
        ('https://accounts.google.com', 'accounts.google.com'),
        'openid email profile',
        # A shared computer must not sign in whoever used Google there last without asking.
        (('prompt', 'select_account'),),
    ),
    IdentityProvider.TELEGRAM: Provider(
        'TELEGRAM_LOGIN_ENABLED',
        'TELEGRAM_LOGIN_CLIENT_ID',
        'TELEGRAM_LOGIN_CLIENT_SECRET',
        'https://oauth.telegram.org/auth',
        'https://oauth.telegram.org/token',
        'https://oauth.telegram.org/.well-known/jwks.json',
        ('https://oauth.telegram.org',),
        # `profile` carries `id`, the Telegram user id. No phone: not needed to sign in.
        'openid profile',
    ),
}


def is_enabled(provider):
    return provider in PROVIDERS and is_on(PROVIDERS[provider].enabled_setting)


def redirect_uri(provider):
    return f'{site_url()}/api/v1/auth/external/{provider}/callback/'


def build_auth_request(provider, next_path):
    config = PROVIDERS[provider]
    return oidc.authorization_request(
        config.auth_url,
        getattr(settings, config.client_id_setting),
        redirect_uri(provider),
        config.scope,
        next_path,
        **dict(config.extra_params),
    )


def claims_from_code(provider, code, flow):
    """The verified id_token claims for the code the provider sent back, or OidcError."""
    config = PROVIDERS[provider]
    client_id = getattr(settings, config.client_id_setting)
    id_token = oidc.request_id_token(
        config.token_url,
        {
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': redirect_uri(provider),
            'client_id': client_id,
            'code_verifier': flow['code_verifier'],
        },
        auth=(client_id, getattr(settings, config.client_secret_setting)),
    )
    return oidc.decode_id_token(
        id_token,
        flow['nonce'],
        client_id=client_id,
        issuer=list(config.issuers),
        jwks_url=config.jwks_url,
    )


def subject_of(provider, claims):
    if provider == IdentityProvider.GOOGLE:
        return claims['sub']
    # The Telegram user id, not `sub`: it stays the same if the login bot or its settings change.
    telegram_id = claims.get('id')
    if type(telegram_id) is not int or telegram_id <= 0:
        raise oidc.OidcError('failed', 'id_token: no Telegram id')
    return str(telegram_id)


def _identity_user(provider, subject):
    identity = ExternalIdentity.objects.select_related('user').filter(provider=provider, subject=subject).first()
    return identity.user if identity else None


def google_owns_address(claims):
    """True if Google is authoritative for the address: Gmail or a Workspace domain (`hd`).

    For any other address `email_verified` only says that it was checked once, maybe long ago.
    """
    email = oidc.verified_email(claims).lower()
    hosted_domain = claims.get('hd')
    return bool(email) and (email.endswith('@gmail.com') or (isinstance(hosted_domain, str) and bool(hosted_domain)))


def find_user(provider, claims):
    """The account to sign in, or OidcError. Never creates a user; Google may add a link by email.

    An account with a password is never linked here: somebody else may have registered the address and be
    waiting for its owner to confirm the letter. Its owner connects Google from the cabinet instead.
    """
    subject = subject_of(provider, claims)
    user = _identity_user(provider, subject)
    if user is not None:
        # Without a password this sign-in is the only way to cancel a scheduled deletion (9.94).
        oidc._ensure_can_sign_in(
            user,
            allow_scheduled_deletion=provider == IdentityProvider.TELEGRAM and not user.has_usable_password(),
        )
        return user
    if provider == IdentityProvider.TELEGRAM:
        raise oidc.OidcError('no_account', 'no user with this Telegram')
    email = oidc.verified_email(claims)
    if not email:
        raise oidc.OidcError('not_allowed', 'email not verified by Google')
    if not google_owns_address(claims):
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise oidc.OidcError('not_allowed', 'Google does not own the address of an existing account')
        raise oidc.OidcError('no_account', 'no user with this email')

    def link(user):
        ExternalIdentity.objects.create(user=user, provider=provider, subject=subject)
        record_connected(user, provider)

    user = oidc.link_by_email(
        email,
        already_linked=lambda user: ExternalIdentity.objects.filter(user=user, provider=provider).exists(),
        link=link,
        require_verified_email=True,
        require_no_password=True,
    )
    logger.info('Sign-in: user %s linked to %s', user.pk, provider)
    return user


def mark_signed_in(provider, user, claims):
    """last_login; the address is confirmed only by a provider that owns it."""
    proves_address = provider == IdentityProvider.GOOGLE and google_owns_address(claims)
    oidc.mark_signed_in(user, claims if proves_address else {})


def record_connected(user, provider, request=None):
    """Audit and a letter to the owner; call inside the transaction that adds the way to sign in."""
    _record(user, provider, AuditAction.USER_IDENTITY_LINK, request, connected=True)


def _record(user, provider, action, request, *, connected):
    log_action(user, action, user, after={'provider': str(provider)}, request=request)
    label = IdentityProvider(provider).label
    transaction.on_commit(lambda: send_sign_in_method_notice(user, label, connected=connected))


def _lock_flow_user(flow):
    """The locked account that started the flow, if that very session is still alive. Call in a transaction."""
    # The version tells apart an account that was given back or logged out everywhere meanwhile.
    user = (
        get_user_model()
        .objects.select_for_update()
        .filter(
            pk=flow['user'],
            session_version=flow['sv'],
        )
        .first()
    )
    if user is None or is_ended({SESSION_ID_CLAIM: flow['sid']}, user):
        raise oidc.OidcError('failed', 'the session that started the flow has ended')
    return user


def confirmed_owner(flow, claims):
    """The locked account without a password whose own Telegram has just confirmed an action (9.94)."""
    subject = subject_of(IdentityProvider.TELEGRAM, claims)
    user = _lock_flow_user(flow)
    oidc._ensure_can_sign_in(user)
    if user.has_usable_password():
        raise oidc.OidcError('not_allowed', f'user {user.pk}: has a password')
    if not ExternalIdentity.objects.filter(user=user, provider=IdentityProvider.TELEGRAM, subject=subject).exists():
        raise oidc.OidcError('wrong_account', f'user {user.pk}: another Telegram confirmed')
    return user


def confirms_in_telegram(user):
    return (
        is_enabled(IdentityProvider.TELEGRAM)
        and not user.has_usable_password()
        and ExternalIdentity.objects.filter(user=user, provider=IdentityProvider.TELEGRAM).exists()
    )


def connect(flow, provider, claims, request):
    """Adds the provider to the account that started the flow from its cabinet, or OidcError."""
    subject = subject_of(provider, claims)
    try:
        with transaction.atomic():
            user = _lock_flow_user(flow)
            oidc._ensure_can_sign_in(user)
            # Otherwise whoever registered somebody else's address would keep a way in past its owner.
            if not user.is_email_verified:
                raise oidc.OidcError('email_not_verified', f'user {user.pk}: email not verified')
            if ExternalIdentity.objects.filter(provider=provider, subject=subject).exclude(user=user).exists():
                raise oidc.OidcError('taken', f'user {user.pk}: {provider} belongs to another account')
            own = ExternalIdentity.objects.filter(user=user, provider=provider).first()
            if own is not None:
                if own.subject != subject:
                    raise oidc.OidcError('already_connected', f'user {user.pk}: another {provider} is connected')
                return
            ExternalIdentity.objects.create(user=user, provider=provider, subject=subject)
            record_connected(user, provider, request)
    except IntegrityError:  # the same identity was connected by a parallel request
        raise oidc.OidcError('taken', f'user {flow["user"]}: concurrent connect') from None


def disconnect(user, provider, request):
    """False if nothing was connected. The caller holds the lock on `user` and has checked the password."""
    deleted, _ = ExternalIdentity.objects.filter(user=user, provider=provider).delete()
    if deleted:
        _record(user, provider, AuditAction.USER_IDENTITY_UNLINK, request, connected=False)
    return bool(deleted)


def disconnect_all(user, *, reason, actor, request=None, chat_unlinked=False):
    """Removes every Google and Telegram sign-in and tells the owner; call inside the caller's transaction.

    `chat_unlinked`: the caller has also unlinked the bot chat, so the owner is told even with no sign-in
    to remove. Keycloak is not touched.
    """
    identities = ExternalIdentity.objects.filter(user=user)
    providers = list(identities.values_list('provider', flat=True))
    if not providers and not chat_unlinked:
        return
    identities.delete()
    for provider in providers:
        log_action(actor, AuditAction.USER_IDENTITY_UNLINK, user, after={'provider': provider},
                   request=request)
    labels = ', '.join(IdentityProvider(provider).label for provider in sorted(providers))
    transaction.on_commit(
        lambda: send_sign_in_methods_removed(user, labels, reason=reason, chat_unlinked=chat_unlinked))


def connected_methods(user):
    """What the cabinet shows for every provider that is switched on. Subjects are never returned."""
    identities = set(ExternalIdentity.objects.filter(user=user).values_list('provider', flat=True))
    return [
        {'provider': str(provider), 'connected': provider in identities}
        for provider in PROVIDERS
        if is_enabled(provider)
    ]


def current_session_id(request):
    """The signed-in session of the request; None for a token issued before sessions were tracked."""
    sid = request.auth.get(SESSION_ID_CLAIM) if request.auth is not None else None
    return sid if sid and UserSession.objects.filter(user=request.user, sid=sid).exists() else None
