"""Payment provider as an adapter (task 3.4b, 06-C2).

`PaymentProvider` is the interface, `LiqPayProvider` is the implementation on top of the protocol
from `liqpay_client.py` (the signature and format did not change). The mode is `LIQPAY_MODE`:
- auto: keys are set and are not placeholders -> mode by `LIQPAY_SANDBOX`
  (default real: LIQPAY_SANDBOX=false); otherwise «не налаштовано»;
- sandbox: test keys of the LiqPay cabinet, no real money is charged (`sandbox=1`);
- real: live mode (`sandbox=0`);
- off: payment is disabled.

The adapter does NOT read `PAYMENTS_ENABLED` (creating payments is closed by the views
via core.c2c.payments_enabled, 6.7).
The callback refusal with an empty key or mode off (503) is done by the view before
`decode_callback` (6.7, minimum from 06-S1).
"""
import logging

from django.conf import settings
from rest_framework import status as http_status
from rest_framework.response import Response

from core.c2c import payments_enabled
from integrations.base import (
    LIQPAY_MODES,
    MODE_AUTO,
    MODE_DEMO,
    MODE_OFF,
    MODE_REAL,
    MODE_SANDBOX,
    BaseProvider,
    ModeResolution,
    configured_mode,
    is_placeholder,
    mode_setting_name,
)

from .liqpay_client import LiqPayClient, LiqPayNotConfigured

logger = logging.getLogger(__name__)

SANDBOX_KEY_PREFIX = 'sandbox_'   # this is how the LiqPay cabinet's test keys start
PAYMENT_UNAVAILABLE_DETAIL = 'Оплата тимчасово недоступна'


class PaymentNotConfigured(Exception):
    """Checkout requested from a provider that is not configured (the caller must check is_configured)."""


class PaymentProvider(BaseProvider):
    """Payment provider interface."""

    @property
    def is_sandbox(self) -> bool:
        raise NotImplementedError

    def create_checkout(self, order_id, amount, currency, description, result_url='', server_url='') -> dict:
        raise NotImplementedError

    def decode_callback(self, data: str, signature: str) -> dict:
        raise NotImplementedError

    def map_status(self, provider_status: str) -> str:
        raise NotImplementedError

    def fetch_status(self, order_id: str) -> dict:
        raise NotImplementedError


class LiqPayProvider(PaymentProvider):
    key = 'liqpay'
    title = 'LiqPay (платежі)'
    env_vars = ('LIQPAY_PUBLIC_KEY', 'LIQPAY_PRIVATE_KEY', 'LIQPAY_SANDBOX')
    checklist_anchor = '2.6'

    # ── keys and mode ────────────────────────────────────────────────────────
    @staticmethod
    def _public_key() -> str:
        return str(getattr(settings, 'LIQPAY_PUBLIC_KEY', '') or '')

    @staticmethod
    def _private_key() -> str:
        return str(getattr(settings, 'LIQPAY_PRIVATE_KEY', '') or '')

    def has_credentials(self) -> bool:
        return not is_placeholder(self._public_key()) and not is_placeholder(self._private_key())

    def resolution(self) -> ModeResolution:
        setting = mode_setting_name(self.key)
        value = configured_mode(self.key)
        if value not in LIQPAY_MODES:
            return ModeResolution(
                MODE_OFF, False,
                f'Помилка конфігурації: недопустиме значення {setting} (потрібно auto, real, sandbox або off)',
                valid=False,
            )
        if value == MODE_OFF:
            return ModeResolution(MODE_OFF, False, f'Вимкнено ({setting}=off)')
        keys_ok = self.has_credentials()
        if not keys_ok:
            if value == MODE_AUTO:
                return ModeResolution(
                    MODE_OFF, False, 'Не налаштовано: немає LIQPAY_PUBLIC_KEY, LIQPAY_PRIVATE_KEY',
                )
            mode = MODE_REAL if value == MODE_REAL else MODE_DEMO
            return ModeResolution(
                mode, False, f'Помилка конфігурації: {setting}={value}, але немає LIQPAY_PUBLIC_KEY, LIQPAY_PRIVATE_KEY',
            )
        if value == MODE_AUTO:
            value = MODE_SANDBOX if getattr(settings, 'LIQPAY_SANDBOX', False) else MODE_REAL
        if value == MODE_SANDBOX:
            return ModeResolution(MODE_DEMO, True, 'Налаштовано: sandbox (реальні гроші не списуються)')
        if self._public_key().startswith(SANDBOX_KEY_PREFIX):
            return ModeResolution(
                MODE_REAL, False,
                'Помилка конфігурації: бойовий режим, але LIQPAY_PUBLIC_KEY - sandbox-ключ',
            )
        return ModeResolution(MODE_REAL, True, 'Налаштовано: бойовий режим')

    @property
    def is_sandbox(self) -> bool:
        """True in sandbox mode. For a provider that is not configured - True (the safe side)."""
        res = self.resolution()
        return not (res.configured and res.mode == MODE_REAL)

    def status(self):
        st = super().status()
        res = self.resolution()
        if res.configured and res.mode == MODE_DEMO:
            st.mode_display = MODE_SANDBOX
            if not self._public_key().startswith(SANDBOX_KEY_PREFIX):
                st.notes.append('Увага: режим sandbox, але LIQPAY_PUBLIC_KEY схожий на бойовий ключ')
        # Two independent levels: the provider mode and whether paid services are open
        # (PAYMENTS_ENABLED, task 4.1).
        enabled = payments_enabled()
        st.notes.append(f'Платежі: {"увімкнено" if enabled else "вимкнено"} (PAYMENTS_ENABLED)')
        return st

    # ── protocol ─────────────────────────────────────────────────────────────
    def _client(self, sandbox: bool | None = None) -> LiqPayClient:
        return LiqPayClient(
            public_key=self._public_key(), private_key=self._private_key(),
            sandbox=self.is_sandbox if sandbox is None else sandbox,
        )

    def create_checkout(self, order_id, amount, currency, description, result_url='', server_url='') -> dict:
        if not self.is_configured():
            raise PaymentNotConfigured(self.resolution().reason)
        return self._client().create_checkout(
            order_id=order_id, amount=amount, currency=currency, description=description,
            result_url=result_url, server_url=server_url,
        )

    def decode_callback(self, data: str, signature: str) -> dict:
        # The view answers 503 before the DB; this is the second line of defence (F1):
        # mode off, invalid or no keys - an exception. The signature is compared via hmac.compare_digest (06-S10).
        if not self.is_configured():
            raise LiqPayNotConfigured(self.resolution().reason)
        return self._client().decode_callback(data, signature)

    def fetch_status(self, order_id: str) -> dict:
        if not self.is_configured():
            raise PaymentNotConfigured(self.resolution().reason)
        return self._client().fetch_status(order_id)

    def map_status(self, provider_status: str) -> str:
        # F6: «sandbox» - a test payment; counted only in the sandbox mode that is really selected
        # (resolution: LIQPAY_MODE=sandbox or auto + LIQPAY_SANDBOX=true), not in the live mode.
        if provider_status == 'sandbox':
            res = self.resolution()
            if not (res.configured and res.mode == MODE_DEMO):
                logger.warning('LiqPay: sandbox status outside sandbox mode - payment not counted')
                return 'failed'
        return LiqPayClient.map_status(provider_status)


def get_payment_provider() -> PaymentProvider:
    """Payment provider factory (currently the only one is LiqPay)."""
    return LiqPayProvider()


def unavailable_response() -> Response:
    """503 for checkout when the provider is not configured or is off. The text is read by PromoteModal from
`detail`."""
    return Response(
        {'detail': PAYMENT_UNAVAILABLE_DETAIL, 'configured': False},
        status=http_status.HTTP_503_SERVICE_UNAVAILABLE,
    )
