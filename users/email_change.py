"""Email change with double confirmation (ROADMAP 9.15).

The new address gets a one-time confirmation link, the old one a notice with a cancel link. Only
hashes of the two tokens are stored, one pending request per user: a newer request replaces both.

A confirmed change can be undone for EMAIL_CHANGE_UNDO_DAYS by a link sent to the previous address, so
that whoever learned the password cannot take the account away for good. The undo token is bound to
nothing the holder of the account can change, and meanwhile nobody else can take that address.
"""
import hashlib
import secrets
from datetime import timedelta
from typing import NamedTuple

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework.exceptions import ValidationError

from audit.models import AuditAction
from audit.services import log_action
from core.admin_code import email_is_second_factor
from telegram_bot.models import TelegramLinkToken, unlink_telegram

from .authentication import lock_authenticated_user
from .emails import (
    send_already_registered_email,
    send_email_change_confirmation,
    send_email_change_notice,
    send_email_changed_notice,
    send_email_restored_notice,
)
from .models import EmailChangeRequest, EmailChangeUndo, ExternalIdentity, OidcIdentity
from .serializers import EmailChangeSerializer
from .services import forget_email_in_admin_history, revoke_all_sessions
from .throttles import clear_email_slot, consume_email_slot


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _binding(user):
    """Changes with the current address or the password, which voids the links sent before."""
    return salted_hmac('users.email_change', f'{user.email}|{user.password}', algorithm='sha256').hexdigest()


def _expiry_cutoff():
    return timezone.now() - timedelta(minutes=settings.EMAIL_CHANGE_TTL_MINUTES)


def _undo_cutoff():
    return timezone.now() - timedelta(days=settings.EMAIL_CHANGE_UNDO_DAYS)


def expires_at(change):
    return change.created_at + timedelta(minutes=settings.EMAIL_CHANGE_TTL_MINUTES)


def pending_change(user):
    change = EmailChangeRequest.objects.filter(user=user, created_at__gt=_expiry_cutoff()).first()
    if change is None or not constant_time_compare(change.binding, _binding(user)):
        return None
    return change


def purge_expired():
    EmailChangeRequest.objects.filter(created_at__lte=_expiry_cutoff()).delete()
    EmailChangeUndo.objects.filter(created_at__lte=_undo_cutoff()).delete()


def _lock_user(pk):
    return get_user_model().objects.select_for_update().get(pk=pk)


def reserved_for_undo(email, user=None):
    """True while an account other than `user` may still take this address back.

    Whoever asks for such an address is answered as for a taken one.
    """
    undos = EmailChangeUndo.objects.filter(old_email__iexact=email, created_at__gt=_undo_cutoff())
    return undos.exclude(user=user).exists() if user else undos.exists()


def _address_taken(email, user):
    others = get_user_model().objects.filter(email__iexact=email).exclude(pk=user.pk)
    return others.exists() or reserved_for_undo(email, user)


def _store_request(locked, new_email):
    """Replaces any pending request of the locked account; returns the tokens of the confirm and cancel links."""
    confirm_token, cancel_token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    EmailChangeRequest.objects.update_or_create(user=locked, defaults={
        'new_email': new_email, 'binding': _binding(locked), 'created_at': timezone.now(),
        'confirm_hash': _digest(confirm_token), 'cancel_hash': _digest(cancel_token),
    })
    return confirm_token, cancel_token


def _write_to_new_address(user, new_email, confirm_token):
    """The link for a free address, the "you already have an account" letter for a taken one.

    False if the letter could not be queued.
    """
    owner = get_user_model().objects.filter(email__iexact=new_email).first()
    if owner is not None:
        return send_already_registered_email(owner)
    if reserved_for_undo(new_email, user):
        return True
    return send_email_change_confirmation(
        new_email, confirm_token, new_password_needed=_returned_to(user, new_email) is not None,
        first_email=user.email is None,
    )


def request_first_email(lock_owner, new_email):
    """An address for an account that has none (9.94): there is no previous one to tell.

    `lock_owner()` proves who is asking and returns the locked row, inside this transaction.
    False if the letter could not be queued: then nothing is kept.
    """
    with transaction.atomic():
        locked = lock_owner()
        # Over the limit of letters per address the answer is the same and nothing changes.
        if not consume_email_slot(new_email, 'change'):
            return True
        confirm_token, _ = _store_request(locked, new_email)
    if _write_to_new_address(locked, new_email, confirm_token):
        return True
    EmailChangeRequest.objects.filter(confirm_hash=_digest(confirm_token)).delete()
    return False


def request_email_change(user, new_email, password):
    """Stores the request and sends both letters. Behaves the same whether the address is taken or free.

    `user` and `password` are checked again under the lock: the account may have been given back to its
    owner since the request was authenticated.

    False if the notice to the current address could not be queued: then nothing is sent or kept.
    """
    with transaction.atomic():
        locked = lock_authenticated_user(user)
        if not locked.check_password(password):
            raise ValidationError({'password': [EmailChangeSerializer.WRONG_PASSWORD]})
        confirm_token, cancel_token = _store_request(locked, new_email)
    if not send_email_change_notice(locked, new_email, cancel_token):
        # Without the notice the owner of the account could not learn about the change and cancel it.
        EmailChangeRequest.objects.filter(confirm_hash=_digest(confirm_token)).delete()
        return False
    _write_to_new_address(locked, new_email, confirm_token)
    return True


class NoticeNotQueued(Exception):
    """The previous address could not be told about the change, so the change was not made."""


def _restored_by_hand(user):
    """A link in a mailbox must not move a privileged account."""
    return user.is_staff or user.is_superuser


def _returned_to(user, email):
    """The oldest live undo that leads back to `email`: taking that address again is a return to it."""
    return EmailChangeUndo.objects.filter(
        user=user, old_email__iexact=email, created_at__gt=_undo_cutoff(),
    ).order_by('pk').first()


def _new_undo_token(user, old_email):
    """The token that lets `old_email` take the account back, or None when no link is to be sent."""
    token = secrets.token_urlsafe(32)
    EmailChangeUndo.objects.create(user=user, old_email=old_email, token_hash=_digest(token))
    # The record still keeps the address reserved for a privileged account, only the link is not sent.
    return None if _restored_by_hand(user) else token


def _give_account_back(user, record):
    """Takes away everything through which somebody else could still reach the account.

    Every way of returning an account to its owner goes through here. `user` is the locked row, inside
    the caller's transaction. `record` is the undo being returned to: it and every later one die, and
    what was bound since it was made is dropped. Without a record the start of the takeover is unknown,
    so everything goes.
    """
    undos = EmailChangeUndo.objects.filter(user=user)
    identities = OidcIdentity.objects.filter(user=user)
    if record is not None:
        undos = undos.filter(pk__gte=record.pk)
        identities = identities.filter(created_at__gte=record.created_at)
    undos.delete()
    identities.delete()  # a sign-in linked by somebody else would survive the new password
    ExternalIdentity.objects.filter(user=user).delete()  # all of them: the owner can connect again
    EmailChangeRequest.objects.filter(user=user).delete()
    TelegramLinkToken.objects.filter(user=user).delete()
    unlink_telegram(user.pk)  # drops the phone verification that rests on the linked chat too
    # A change cannot be confirmed with a deletion scheduled, so this one was asked for after it.
    user.deletion_scheduled_at = None
    user.set_unusable_password()  # saving it ends all sessions and voids password reset links
    changed = ['password', 'deletion_scheduled_at']
    if user.phone_verified_at is not None and (record is None or user.phone_verified_at >= record.created_at):
        user.verified_phone = user.phone_verified_at = None
        changed += ['verified_phone', 'phone_verified_at']
    user.save(update_fields=changed)
    # Resets asked for while the account had another address sent nothing, but used up the limit.
    clear_email_slot(user.email)


class ConfirmedEmail(NamedTuple):
    user: object
    password_reset_required: bool  # the account was given back: nobody stays signed in


def confirm_email_change(token, request=None):
    """Applies the change and ends all sessions. Returns ConfirmedEmail, or None for any unusable link.

    A return to an address that can still undo gives the account back to its owner: whoever made the
    changes in between knew the password.

    Raises NoticeNotQueued, leaving everything as it was, if the previous address cannot be told.
    """
    change = EmailChangeRequest.objects.filter(
        confirm_hash=_digest(token), created_at__gt=_expiry_cutoff(),
    ).first()
    if change is None:
        return None
    try:
        with transaction.atomic():
            user = _lock_user(change.user_id)
            # Compare-and-delete: one of two parallel confirmations gets the row, and a newer request
            # has already replaced the hash.
            claimed, _ = EmailChangeRequest.objects.filter(pk=change.pk, confirm_hash=change.confirm_hash).delete()
            usable = (
                user.is_active and not user.is_banned and user.deleted_at is None
                and user.deletion_scheduled_at is None
                and not email_is_second_factor(user)
                and constant_time_compare(change.binding, _binding(user))
            )
            if not claimed or not usable or _address_taken(change.new_email, user):
                return None
            old_email = user.email
            returned_to = _returned_to(user, change.new_email)
            user.email = change.new_email
            user.is_email_verified = True
            user.save(update_fields=['email', 'is_email_verified'])
            if returned_to is None:
                revoke_all_sessions(user)
            else:
                _give_account_back(user, returned_to)
            log_action(user, AuditAction.USER_EMAIL_CHANGE, user, request=request)
            if old_email:  # a first address (9.94) leaves nothing behind to forget, undo or tell
                forget_email_in_admin_history(user, old_email)
                undo_token = None if returned_to else _new_undo_token(user, old_email)
                # Last, so that a failure here rolls the whole change back.
                if not send_email_changed_notice(old_email, user.email, undo_token):
                    raise NoticeNotQueued
    except IntegrityError:  # another account took the address between the check and the save
        return None
    return ConfirmedEmail(user, password_reset_required=returned_to is not None)


def undo_email_change(token, request=None):
    """Gives the account back to the previous address. Returns the user, or None for any unusable link.

    Links of later changes die with it, links of earlier ones stay: the oldest address has the last word.
    The password becomes unusable, so the owner sets a new one through the password reset. A privileged
    account is refused like a bad link.
    """
    record = EmailChangeUndo.objects.filter(token_hash=_digest(token), created_at__gt=_undo_cutoff()).first()
    if record is None:
        return None
    try:
        with transaction.atomic():
            user = _lock_user(record.user_id)
            if user.deleted_at is not None or _restored_by_hand(user):
                return None
            # Compare-and-delete: an undo of an earlier change may have voided this link meanwhile.
            claimed, _ = EmailChangeUndo.objects.filter(pk=record.pk).delete()
            if not claimed:
                return None
            replaced_email = user.email
            user.email = record.old_email
            user.is_email_verified = True
            user.save(update_fields=['email', 'is_email_verified'])
            _give_account_back(user, record)
            forget_email_in_admin_history(user, replaced_email)
            log_action(user, AuditAction.USER_EMAIL_RESTORE, user, request=request)
    except IntegrityError:  # the address was given to another account by hand
        return None
    # Whoever reads the replaced address must not learn about it from a silent sign-out.
    send_email_restored_notice(replaced_email)
    return user


def drop_email_changes(user, *, by_owner):
    """For an address changed in the admin: links sent before must not move the account afterwards.

    Support changes the address of somebody else to give the account back, so then everything goes.
    """
    with transaction.atomic():
        if by_owner:
            EmailChangeUndo.objects.filter(user=user).delete()
            EmailChangeRequest.objects.filter(user=user).delete()
            revoke_all_sessions(user)
        else:
            _give_account_back(_lock_user(user.pk), None)


def cancel_email_change(token):
    """True if the link from the old address dropped a pending request."""
    deleted, _ = EmailChangeRequest.objects.filter(
        cancel_hash=_digest(token), created_at__gt=_expiry_cutoff(),
    ).delete()
    return bool(deleted)
