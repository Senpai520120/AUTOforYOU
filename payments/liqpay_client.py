"""
LiqPay API client — Python 3.12+.

Implements the LiqPay v3 protocol:
  data      = base64(json(params))
  signature = base64(sha1(private_key + data + private_key))

The official SDK (liqpay/sdk-python) is Python 2 only, so the protocol
is implemented directly. The logic is identical to the SDK (~20 lines).

Low-level protocol. The views do not use the client directly: see `payments/providers.py`
(`LIQPAY_MODE` modes, status «не налаштовано»).
"""
import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import httpx

from integrations.base import http_timeout, is_placeholder

LIQPAY_CHECKOUT_URL = 'https://www.liqpay.com/api/3/checkout'
LIQPAY_API_URL = 'https://www.liqpay.ua/api/request'
CHECKOUT_LIFETIME = timedelta(days=1)


class LiqPaySignatureError(Exception):
    pass


class LiqPayNotConfigured(Exception):
    """The key is empty or a placeholder: anyone can forge a signature made with such a key (F1, 1.15)."""


class LiqPayClient:
    def __init__(self, public_key: str, private_key: str, sandbox: bool = False):
        self.public_key = public_key
        self.private_key = private_key
        self.sandbox = sandbox

    @classmethod
    def from_settings(cls) -> 'LiqPayClient':
        from django.conf import settings as django_settings
        return cls(
            public_key=getattr(django_settings, 'LIQPAY_PUBLIC_KEY', ''),
            private_key=getattr(django_settings, 'LIQPAY_PRIVATE_KEY', ''),
            sandbox=getattr(django_settings, 'LIQPAY_SANDBOX', False),
        )

    # ── Signature ───────────────────────────────────────────────────────────────

    def _sign(self, data: str) -> str:
        raw = self.private_key + data + self.private_key
        return base64.b64encode(hashlib.sha1(raw.encode('utf-8')).digest()).decode('utf-8')  # noqa: S324 - the LiqPay signature is defined as SHA-1

    def _encode_params(self, params: dict) -> str:
        return base64.b64encode(json.dumps(params, ensure_ascii=False).encode('utf-8')).decode('utf-8')

    # ── Creating checkout ──────────────────────────────────────────────────────

    def create_checkout(
        self,
        order_id: str,
        amount: str,
        currency: str,
        description: str,
        result_url: str = '',
        server_url: str = '',
    ) -> dict:
        """
        Returns a dict with fields:
          checkout_url  — link to redirect the buyer to
          form_data     — {data, signature} for the HTML form
        """
        params = {
            'version': 3,
            'public_key': self.public_key,
            'action': 'pay',
            'amount': str(amount),
            'currency': currency,
            'description': description,
            'order_id': order_id,
            'sandbox': 1 if self.sandbox else 0,
            # An old form must not be paid at a price that has changed since. LiqPay reads the date as UTC.
            'expired_date': f'{datetime.now(UTC) + CHECKOUT_LIFETIME:%Y-%m-%d %H:%M:%S}',
        }
        if result_url:
            params['result_url'] = result_url
        if server_url:
            params['server_url'] = server_url

        data = self._encode_params(params)
        signature = self._sign(data)

        return {
            'checkout_url': f'{LIQPAY_CHECKOUT_URL}?data={data}&signature={signature}',
            'form_data': {'data': data, 'signature': signature},
            'sandbox': self.sandbox,
        }

    # ── Status request ────────────────────────────────────────────────────────

    def fetch_status(self, order_id: str) -> dict:
        """What LiqPay knows about an order: the callback fields, or `err_code` (`payment_not_found`: never paid)."""
        data = self._encode_params({
            'version': 3, 'public_key': self.public_key, 'action': 'status', 'order_id': order_id,
        })
        response = httpx.post(LIQPAY_API_URL, data={'data': data, 'signature': self._sign(data)},
                              timeout=http_timeout())
        response.raise_for_status()
        answer = response.json()
        if not isinstance(answer, dict):
            raise ValueError('LiqPay status answer is not an object')
        return answer

    # ── Decoding the callback ─────────────────────────────────────────────────

    def decode_callback(self, data: str, signature: str) -> dict:
        """
        Checks the LiqPay callback signature and returns the unpacked data.
        Raises LiqPaySignatureError if the signature does not match, and LiqPayNotConfigured
        if the private key is empty or a placeholder
        (a signature with an empty key = base64(sha1(data)) is available to anyone).
        """
        if is_placeholder(self.private_key):
            raise LiqPayNotConfigured('LIQPAY_PRIVATE_KEY не задан.')
        expected = self._sign(data)
        if not hmac.compare_digest(expected.encode('utf-8'), str(signature).encode('utf-8')):
            raise LiqPaySignatureError(
                'Неверная подпись LiqPay — возможна подделка колбэка.'
            )
        return json.loads(base64.b64decode(data).decode('utf-8'))

    # ── Mapping LiqPay statuses → internal ─────────────────────────────────

    @staticmethod
    def map_status(liqpay_status: str) -> str:
        _MAP = {
            'success': 'completed',
            'sandbox': 'completed',  # counted only when LIQPAY_SANDBOX=true: see LiqPayProvider.map_status
            'wait_accept': 'pending',
            'processing': 'pending',
            'failure': 'failed',
            'error': 'failed',
            'reversed': 'reversed',
            'subscribed': 'completed',
        }
        return _MAP.get(liqpay_status, 'pending')
