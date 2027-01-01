"""Login via Keycloak (SSO-1): authorization code + PKCE, id_token check, user lookup.

Keycloak only answers "who you are". Roles, bans and deletion stay here: login via SSO
does not change role and groups, and a user blocked in AUTOforYOU does not get in even with a correct AD
password.

One person = one email: in the realm `duplicateEmailsAllowed: false`. Linking — first by `sub`
(OidcIdentity), then by email, but only if Keycloak confirmed the address (`email_verified is True`).
We do not link privileged users by email: otherwise any Keycloak account with the admin's address
would get their rights. They are linked by `manage.py link_oidc_user`.

Keycloak tokens are never stored or logged.
"""
import base64
import hashlib
import hmac
import logging
import secrets
from urllib.parse import urlencode

import httpx
import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.db import IntegrityError, transaction

from .models import CustomUser, ExternalIdentity, OidcIdentity
from .services import lift_expired_ban

logger = logging.getLogger(__name__)

SCOPE = 'openid email profile'
TOKEN_TIMEOUT = 5
PRIVILEGED_ROLES = (CustomUser.Role.BROKER, CustomUser.Role.MODERATOR, CustomUser.Role.ADMIN)


class OidcError(Exception):
    """Login refusal. `code` goes to the user (?sso_error=), `reason` — only to the log."""

    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code
        self.reason = reason


def _endpoint(base, name):
    return f'{base}/protocol/openid-connect/{name}'


def auth_endpoint():
    return _endpoint(settings.OIDC_BROWSER_URL, 'auth')


def logout_endpoint():
    return _endpoint(settings.OIDC_BROWSER_URL, 'logout')


def token_endpoint():
    return _endpoint(settings.OIDC_BACKEND_URL, 'token')


def certs_endpoint():
    return _endpoint(settings.OIDC_BACKEND_URL, 'certs')


def _code_challenge(verifier):
    digest = hashlib.sha256(verifier.encode('ascii')).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')


def authorization_request(endpoint, client_id, redirect_uri, scope, next_path, **extra_params):
    """Authorization code + PKCE: the provider URL and what the signed cookie keeps until the return."""
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(32)
    params = {
        'client_id': client_id,
        'response_type': 'code',
        'scope': scope,
        'redirect_uri': redirect_uri,
        'state': state,
        'nonce': nonce,
        'code_challenge': _code_challenge(code_verifier),
        'code_challenge_method': 'S256',
        **extra_params,
    }
    flow = {'state': state, 'nonce': nonce, 'code_verifier': code_verifier, 'next': next_path}
    return f'{endpoint}?{urlencode(params)}', flow


def build_auth_request(next_path):
    """The Keycloak URL and what to put into the signed cookie until the user returns."""
    return authorization_request(
        auth_endpoint(), settings.OIDC_CLIENT_ID, settings.OIDC_REDIRECT_URI, SCOPE, next_path,
    )


def request_id_token(url, data, **kwargs):
    """Token endpoint: code -> id_token. Access and refresh tokens of the provider are not kept."""
    try:
        response = httpx.post(url, data=data, timeout=TOKEN_TIMEOUT, **kwargs)
        body = response.json() if response.status_code == 200 else {}
    except (httpx.HTTPError, ValueError) as exc:
        raise OidcError('failed', f'token endpoint: {type(exc).__name__}') from None
    id_token = body.get('id_token') if isinstance(body, dict) else None
    if not isinstance(id_token, str) or not id_token:
        raise OidcError('failed', f'token endpoint: HTTP {response.status_code}, no id_token')
    return id_token


def exchange_code(code, code_verifier):
    """code -> id_token. Keycloak's access/refresh are not needed: our JWTs live on from here."""
    return request_id_token(token_endpoint(), {
        'grant_type': 'authorization_code',
        'code': code,
        'redirect_uri': settings.OIDC_REDIRECT_URI,
        'client_id': settings.OIDC_CLIENT_ID,
        'client_secret': settings.OIDC_CLIENT_SECRET,
        'code_verifier': code_verifier,
    })


_jwk_clients = {}


def _jwk_client(url=None):
    # Realm keys are cached per process (PyJWKClient itself rereads the set when there is a new kid).
    url = url or certs_endpoint()
    client = _jwk_clients.get(url)
    if client is None:
        client = _jwk_clients[url] = jwt.PyJWKClient(url, cache_keys=True, timeout=TOKEN_TIMEOUT)
    return client


def decode_id_token(id_token, nonce, *, client_id, issuer, jwks_url=None):
    """Signature, expiry, audience, issuer, azp and nonce of an id_token, or OidcError."""
    try:
        key = _jwk_client(jwks_url).get_signing_key_from_jwt(id_token).key
        claims = jwt.decode(
            id_token, key,
            algorithms=['RS256'],
            audience=client_id,
            issuer=issuer,
            options={'require': ['exp', 'iat', 'iss', 'aud', 'sub']},
        )
    except jwt.PyJWTError as exc:
        raise OidcError('failed', f'id_token: {type(exc).__name__}') from None
    # OIDC Core 3.1.3.7: with several audiences azp must be our client_id.
    if claims.get('azp', client_id) != client_id:
        raise OidcError('failed', 'id_token: foreign azp')
    if not nonce or not hmac.compare_digest(str(claims.get('nonce', '')), nonce):
        raise OidcError('failed', 'id_token: nonce mismatch')
    if not isinstance(claims['sub'], str) or not claims['sub']:
        raise OidcError('failed', 'id_token: empty sub')
    return claims


def verify_id_token(id_token, nonce):
    return decode_id_token(id_token, nonce, client_id=settings.OIDC_CLIENT_ID, issuer=settings.OIDC_ISSUER)


def verified_email(claims):
    """Email, if Keycloak confirmed that it belongs to a person; otherwise ''."""
    if claims.get('email_verified') is True:
        email = claims.get('email')
        return email.strip() if isinstance(email, str) else ''
    return ''


def is_privileged(user):
    return user.is_staff or user.is_superuser or user.role in PRIVILEGED_ROLES


def _ensure_can_sign_in(user, *, allow_scheduled_deletion=False):
    lift_expired_ban(user)
    for blocked, reason in (
        (not user.is_active, 'inactive'),
        (user.is_banned, 'banned'),
        (user.deleted_at is not None, 'deleted'),
        (user.deletion_scheduled_at is not None and not allow_scheduled_deletion, 'deletion scheduled'),
    ):
        if blocked:
            raise OidcError('not_allowed', f'user {user.pk}: {reason}')


def find_user(claims):
    """AUTOforYOU user for verified claims, or OidcError. Does not create new ones."""
    sub = claims['sub']
    identity = OidcIdentity.objects.select_related('user').filter(sub=sub).first()
    if identity is not None:
        _ensure_can_sign_in(identity.user)
        return identity.user

    email = verified_email(claims)
    if not email:
        raise OidcError('not_allowed', 'email not verified by Keycloak')
    user = link_by_email(
        email,
        already_linked=lambda user: OidcIdentity.objects.filter(user=user).exists(),
        link=lambda user: OidcIdentity.objects.create(user=user, sub=sub),
    )
    logger.info('SSO: user %s linked to Keycloak account', user.pk)
    return user


def link_by_email(email, *, already_linked, link, require_verified_email=False, require_no_password=False):
    """The account with this verified address, linked by `link(user)`; or OidcError.

    `require_verified_email`: refuse an unconfirmed local address even without a usable password.
    `require_no_password`: refuse an account that has a password, however confirmed its address is.
    """
    # `iexact=None` is IS NULL: without an address nobody is looked for.
    users = list(get_user_model().objects.filter(email__iexact=email)[:2]) if email else []
    if not users:
        raise OidcError('no_account', 'no user with this email')
    if len(users) > 1:
        raise OidcError('not_allowed', 'email is ambiguous')
    user = users[0]
    if is_privileged(user):
        raise OidcError('not_allowed', f'user {user.pk}: privileged, link with link_oidc_user')
    _ensure_can_sign_in(user)
    if not user.is_email_verified and (require_verified_email or user.has_usable_password()):
        # Someone could register the account with a password on a stranger's address: the owner of the address must
        # not end up in it.
        raise OidcError('not_allowed', f'user {user.pk}: local email not verified')
    if require_no_password and user.has_usable_password():
        raise OidcError('not_allowed', f'user {user.pk}: has a password, connect from the cabinet')
    if already_linked(user):
        raise OidcError('not_allowed', f'user {user.pk}: linked to another sub')
    try:
        with transaction.atomic():
            # The account may have been given back to its owner (9.15) since it was read: the address in the
            # claims is then somebody else's, and a link made now would outlive the clean-up.
            locked = get_user_model().objects.select_for_update().filter(
                pk=user.pk, email__iexact=email, session_version=user.session_version,
            ).first()
            # Rights may be granted without a new session version, so they are read again under the lock.
            if locked is None or is_privileged(locked):
                raise OidcError('not_allowed', f'user {user.pk}: changed during sign-in')
            # A confirmed address does not prove who made the account: somebody may have signed up through Telegram,
            # added this address and waited for its owner to open the letter (9.94).
            if ExternalIdentity.objects.filter(user=user).exists():
                raise OidcError('not_allowed', f'user {user.pk}: has an external sign-in, connect from the cabinet')
            link(user)
    except IntegrityError:
        # Two first logins at the same time: the link has already been created by another request. We do not guess
        # whose it is.
        raise OidcError('not_allowed', f'user {user.pk}: concurrent link') from None
    return user


def mark_signed_in(user, claims):
    """last_login and the confirmed email. role, groups and session_version are not touched."""
    update_last_login(type(user), user)
    email = verified_email(claims)
    if email and not user.is_email_verified and (user.email or '').lower() == email.lower():
        user.is_email_verified = True
        user.save(update_fields=['is_email_verified'])


def keycloak_logout_url():
    """Keycloak logout, so that its session ends too (otherwise SSO would let you straight back in)."""
    params = {'client_id': settings.OIDC_CLIENT_ID}
    if settings.OIDC_POST_LOGOUT_REDIRECT_URI:
        params['post_logout_redirect_uri'] = settings.OIDC_POST_LOGOUT_REDIRECT_URI
    return f'{logout_endpoint()}?{urlencode(params)}'
