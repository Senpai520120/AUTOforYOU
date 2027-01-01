from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import serializers

from core.phones import normalize_phone
from metrics.models import MetricKey
from metrics.services import record_metric

from . import social
from .consents import record_consents
from .display import media_url
from .models import (
    AccountType,
    ConsentDocument,
    ConsentMethod,
    CustomUser,
    DealerApplication,
    ImportRegion,
    TrustedShop,
)


def _first_touch(raw) -> dict:
    """Source of the first touch for CustomUser; a cleanup error does not prevent registration."""
    from core.attribution import clean_attribution
    try:
        data = clean_attribution(raw)
    except Exception:
        return {}
    return {
        'first_touch_utm': data['utm'], 'first_touch_referrer': data['referrer'],
        'first_touch_entry_url': data['entry_page_url'],
    }


def require_registration_consents(attrs):
    """The two ticks every new account needs, whichever way it is created."""
    if not attrs.pop('agreed_to_terms'):
        raise serializers.ValidationError(
            {'agreed_to_terms': 'Необхідно погодитися з умовами використання.'}
        )
    if not attrs.pop('confirmed_age_18'):
        raise serializers.ValidationError(
            {'confirmed_age_18': 'Підтвердіть, що вам виповнилося 18 років.'}
        )


def create_account(*, attribution=None, **fields):
    """A new user with the consents given at sign-up. `password=None` leaves the password unusable.

    `email=None`: an account without an address, which has no password either (9.94).
    """
    source = _first_touch(attribution)
    with transaction.atomic():
        if fields['email'] is None:
            del fields['email'], fields['password']
            user = CustomUser.objects.create_user_without_email(**fields, **source)
        else:
            user = CustomUser.objects.create_user(**fields, **source)
        user.agreed_to_terms_at = timezone.now()
        user.save(update_fields=['agreed_to_terms_at'])
        record_consents(
            user, [ConsentDocument.TERMS, ConsentDocument.PRIVACY, ConsentDocument.AGE_18],
            ConsentMethod.REGISTER,
        )
        record_metric(MetricKey.REGISTRATION)  # on_commit inside: a rollback of the registration does not count
    return user


def _choice_list(choices, **kwargs):
    return serializers.ListField(
        child=serializers.ChoiceField(choices=choices), required=False, max_length=len(choices), **kwargs,
    )


def _clean_account_profile(attrs, user=None):
    """Normalises account_types / import_regions; `user` supplies the half missing from a partial update."""
    if 'account_types' not in attrs and 'import_regions' not in attrs:
        return
    current = user or CustomUser()
    types = attrs.get('account_types', current.account_types)
    importer = AccountType.IMPORTER in types
    # Dropping the importer type drops its regions; regions sent explicitly without it are an error.
    regions = attrs.get('import_regions', current.import_regions if importer else [])
    if not types:
        raise serializers.ValidationError({'account_types': ['Оберіть хоча б один тип.']})
    if importer and not regions:
        raise serializers.ValidationError({'import_regions': ['Оберіть хоча б один регіон.']})
    if regions and not importer:
        raise serializers.ValidationError({'import_regions': ['Регіони вказує лише той, хто пригоняє авто.']})
    attrs['account_types'] = [value for value in AccountType.values if value in types]
    attrs['import_regions'] = [value for value in ImportRegion.values if value in regions]


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    password2 = serializers.CharField(write_only=True, label='Підтвердження пароля')
    agreed_to_terms = serializers.BooleanField(write_only=True)
    # Confirmation of 18+ (Q-step 7): without it 400. The text version and date — per the mechanics of Н-32.
    confirmed_age_18 = serializers.BooleanField(write_only=True)
    # Source of visit from sessionStorage (2.14): any JSON; garbage is silently discarded in create.
    attribution = serializers.JSONField(write_only=True, required=False, allow_null=True)
    account_types = _choice_list(AccountType.choices, write_only=True)
    import_regions = _choice_list(ImportRegion.choices, write_only=True)
    # A8: only in the 201 response; false — mail is not configured (the same for a new and a busy email).
    email_sent = serializers.BooleanField(read_only=True)
    # The role is not accepted at registration: the role field in the request is silently ignored
    # (DRF drops unknown keys), the user is always a buyer.
    # dealer is set only by approve_application; broker/moderator/admin — by the admin.

    class Meta:
        model = CustomUser
        fields = (
            'email', 'password', 'password2', 'first_name', 'last_name', 'phone', 'agreed_to_terms',
            'confirmed_age_18', 'attribution', 'email_sent', 'account_types', 'import_regions',
        )
        # Email uniqueness is checked by RegisterView (01-S11: a duplicate is not revealed).
        # Required: the model allows no address only for a Telegram sign-up.
        extra_kwargs = {'email': {'validators': [], 'required': True, 'allow_null': False, 'allow_blank': False}}

    def validate_email(self, value):
        return value.strip().lower()  # D2: one case in all paths

    def validate_phone(self, value):
        return normalize_phone(value) if value else ''  # D7: the phone is optional

    def validate(self, attrs):
        if attrs['password'] != attrs.pop('password2'):
            raise serializers.ValidationError({'password': 'Паролі не збігаються.'})
        # D3: UserAttributeSimilarityValidator compares the password with the email and the name.
        candidate = CustomUser(
            email=attrs.get('email', ''), first_name=attrs.get('first_name', ''),
            last_name=attrs.get('last_name', ''),
        )
        try:
            validate_password(attrs['password'], candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': list(exc.messages)}) from exc
        require_registration_consents(attrs)
        _clean_account_profile(attrs)
        return attrs

    def create(self, validated_data):
        return create_account(**validated_data)


class UserProfileSerializer(serializers.ModelSerializer):
    is_admin_role = serializers.BooleanField(read_only=True)
    # The final deletion date in the cancellation period (1.8): banner «Акаунт буде видалено <дата>».
    deletion_scheduled_for = serializers.SerializerMethodField()
    # 4.10: a flag for the step "Confirm the phone" (the number itself — only to the owner, in their own profile).
    phone_verified = serializers.SerializerMethodField()
    account_types = _choice_list(AccountType.choices)
    import_regions = _choice_list(ImportRegion.choices)
    # A master profile can exist without the self-declared «master» type; the cabinet shows its sections anyway.
    has_master_profile = serializers.SerializerMethodField()
    # An account made through Google has none, and deletion asks for one.
    has_password = serializers.BooleanField(source='has_usable_password', read_only=True)
    # One's own photo, so no visibility rule: the small copy for the header and the full one for the profile.
    avatar_url = serializers.SerializerMethodField()
    avatar_full_url = serializers.SerializerMethodField()
    # Actions that ask for the password are confirmed in Telegram instead (9.94).
    telegram_confirmation = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = (
            'id', 'email', 'first_name', 'last_name', 'phone', 'role',
            'is_verified_dealer', 'is_staff', 'is_admin_role', 'is_email_verified',
            'created_at', 'telegram_id', 'deletion_scheduled_for', 'phone_verified', 'verified_phone',
            'account_types', 'import_regions', 'has_master_profile', 'has_password', 'telegram_confirmation',
            'avatar_url', 'avatar_full_url',
        )
        # role is read-only: changing the role is not self-service.
        # Without this PATCH /auth/profile/ {"role": "admin"} passed and opened
        # the B2B board and other people's correspondence on import listings.
        #
        # is_staff is returned so the front end can show admin sections by
        # the same flag by which the backend checks them. Previously the header
        # relied on role, and a user with role='admin' saw
        # the link to the B2B board and got 403 in response.
        read_only_fields = (
            'id', 'email', 'role', 'is_verified_dealer', 'is_staff',
            'is_admin_role', 'is_email_verified', 'created_at', 'telegram_id', 'verified_phone',
        )

    def validate_phone(self, value):
        return normalize_phone(value) if value else ''

    def validate(self, attrs):
        _clean_account_profile(attrs, self.instance)
        return attrs

    def update(self, instance, validated_data):
        # Only the sent fields: a full save would bring back an email or session_version changed meanwhile.
        for name, value in validated_data.items():
            setattr(instance, name, value)
        instance.save(update_fields=list(validated_data))
        return instance

    def get_avatar_url(self, obj) -> str | None:
        return media_url(obj.avatar_thumbnail, self.context.get('request'))

    def get_avatar_full_url(self, obj) -> str | None:
        return media_url(obj.avatar, self.context.get('request'))

    def get_telegram_confirmation(self, obj) -> bool:
        return social.confirms_in_telegram(obj)

    def get_phone_verified(self, obj) -> bool:
        return obj.phone_verified_at is not None

    def get_has_master_profile(self, obj) -> bool:
        return hasattr(obj, 'pro_profile')

    def get_deletion_scheduled_for(self, obj) -> str | None:
        from .services import deletion_due_at
        due = deletion_due_at(obj)
        return due.isoformat() if due else None


class AccountDeleteSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, max_length=128)

    def validate_password(self, value):
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError('Невірний пароль.')
        return value


class TrustedShopSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrustedShop
        fields = ('id', 'name', 'type', 'contacts', 'rating', 'notes', 'created_at', 'updated_at')
        read_only_fields = ('id', 'created_at', 'updated_at')

    def create(self, validated_data):
        validated_data['owner'] = self.context['request'].user
        return super().create(validated_data)


class DealerApplicationCreateSerializer(serializers.ModelSerializer):
    # The form collects full name, phone and a link to the EDR extract. The checkbox on the front end
    # shows consent but cannot prove it — a direct POST to the API
    # passed by. Now an application without consent is not created.
    agreed_to_processing = serializers.BooleanField(write_only=True)
    confirmed_age_18 = serializers.BooleanField(write_only=True)

    class Meta:
        model = DealerApplication
        fields = (
            'company_name', 'full_name', 'contact_phone', 'documents',
            'agreed_to_processing', 'confirmed_age_18',
        )

    def validate_contact_phone(self, value):
        return normalize_phone(value)

    def validate(self, attrs):
        # pop, not just a read: apply_for_dealer accepts **validated_data
        # and an extra key would break the call.
        if not attrs.pop('agreed_to_processing'):
            raise serializers.ValidationError(
                {'agreed_to_processing': 'Необхідна згода на обробку персональних даних.'}
            )
        if not attrs.pop('confirmed_age_18'):
            raise serializers.ValidationError(
                {'confirmed_age_18': 'Підтвердіть, що вам виповнилося 18 років.'}
            )
        return attrs


class DealerApplicationSerializer(serializers.ModelSerializer):
    class Meta:
        model = DealerApplication
        fields = (
            'id', 'company_name', 'full_name', 'contact_phone', 'documents',
            'status', 'review_notes', 'created_at', 'reviewed_at',
            'agreed_to_processing_at',
        )
        read_only_fields = fields


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return value.strip().lower()


class PasswordResetConfirmSerializer(serializers.Serializer):
    """uid and token are checked FIRST: without a valid link we do not reveal details about the password."""
    INVALID_LINK = 'Посилання недійсне або термін його дії минув.'

    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)
    new_password = serializers.CharField(write_only=True, max_length=128)
    new_password2 = serializers.CharField(write_only=True, max_length=128)

    def validate(self, attrs):
        user_model = get_user_model()
        try:
            user = user_model.objects.get(pk=force_str(urlsafe_base64_decode(attrs['uid'])))
        except (TypeError, ValueError, OverflowError, user_model.DoesNotExist):
            user = None
        if user is None or not user.is_active or not default_token_generator.check_token(user, attrs['token']):
            raise serializers.ValidationError({'detail': self.INVALID_LINK})
        if attrs['new_password'] != attrs['new_password2']:
            raise serializers.ValidationError({'new_password2': 'Паролі не збігаються.'})
        try:
            validate_password(attrs['new_password'], user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'new_password': list(exc.messages)}) from exc
        attrs['user'] = user
        return attrs


class PasswordChangeSerializer(serializers.Serializer):
    WRONG_OLD_PASSWORD = 'Поточний пароль невірний.'  # noqa: S105 - a message to the user, not a password

    old_password = serializers.CharField(write_only=True, max_length=128)
    new_password = serializers.CharField(write_only=True, max_length=128)
    new_password2 = serializers.CharField(write_only=True, max_length=128)
    disconnect_sign_in_methods = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        user = self.context['request'].user
        if not user.check_password(attrs['old_password']):
            raise serializers.ValidationError({'old_password': self.WRONG_OLD_PASSWORD})
        if attrs['new_password'] != attrs['new_password2']:
            raise serializers.ValidationError({'new_password2': 'Паролі не збігаються.'})
        if attrs['new_password'] == attrs['old_password']:
            raise serializers.ValidationError({'new_password': 'Новий пароль має відрізнятися від поточного.'})
        try:
            validate_password(attrs['new_password'], user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'new_password': list(exc.messages)}) from exc
        return attrs


class NewEmailSerializer(serializers.Serializer):
    new_email = serializers.EmailField(max_length=254)

    def validate_new_email(self, value):
        value = value.strip().lower()
        if value == (self.context['request'].user.email or '').lower():
            raise serializers.ValidationError('Це ваша поточна адреса.')
        return value


class EmailChangeSerializer(NewEmailSerializer):
    password = serializers.CharField(write_only=True, max_length=128)

    WRONG_PASSWORD = 'Невірний пароль.'  # noqa: S105 - a message to the user, not a password

    def validate_password(self, value):
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError(self.WRONG_PASSWORD)
        return value


class EmailChangeTokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=128)
