"""
LiqPay API client — Python 3.12+.

Реализует протокол LiqPay v3:
  data      = base64(json(params))
  signature = base64(sha1(private_key + data + private_key))

Официальный SDK (liqpay/sdk-python) — Python 2 only, поэтому реализуем
протокол напрямую. Логика идентична SDK (~20 строк).

Низкоуровневый протокол. Во вью клиент напрямую не используется: см. `payments/providers.py`
(режимы `LIQPAY_MODE`, статус «не налаштовано»).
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
    """Ключ пустой или плейсхолдер: подпись с таким ключом подделывается кем угодно (F1, 1.15)."""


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

    # ── Подпись ───────────────────────────────────────────────────────────────

    def _sign(self, data: str) -> str:
        raw = self.private_key + data + self.private_key
        return base64.b64encode(hashlib.sha1(raw.encode('utf-8')).digest()).decode('utf-8')

    def _encode_params(self, params: dict) -> str:
        return base64.b64encode(json.dumps(params, ensure_ascii=False).encode('utf-8')).decode('utf-8')

    # ── Создание чекаута ──────────────────────────────────────────────────────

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
        Возвращает dict с полями:
          checkout_url  — ссылка для редиректа покупателя
          form_data     — {data, signature} для HTML-формы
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

    # ── Декодирование колбэка ─────────────────────────────────────────────────

    def decode_callback(self, data: str, signature: str) -> dict:
        """
        Проверяет подпись колбэка LiqPay и возвращает распакованные данные.
        Поднимает LiqPaySignatureError при несовпадении подписи и LiqPayNotConfigured при пустом/плейсхолдерном
        приватном ключе (подпись пустым ключом = base64(sha1(data)) доступна любому).
        """
        if is_placeholder(self.private_key):
            raise LiqPayNotConfigured('LIQPAY_PRIVATE_KEY не задан.')
        expected = self._sign(data)
        if not hmac.compare_digest(expected.encode('utf-8'), str(signature).encode('utf-8')):
            raise LiqPaySignatureError(
                'Неверная подпись LiqPay — возможна подделка колбэка.'
            )
        return json.loads(base64.b64decode(data).decode('utf-8'))

    # ── Маппинг статусов LiqPay → внутренний ─────────────────────────────────

    @staticmethod
    def map_status(liqpay_status: str) -> str:
        _MAP = {
            'success': 'completed',
            'sandbox': 'completed',  # засчитывается только при LIQPAY_SANDBOX=true: см. LiqPayProvider.map_status
            'wait_accept': 'pending',
            'processing': 'pending',
            'failure': 'failed',
            'error': 'failed',
            'reversed': 'reversed',
            'subscribed': 'completed',
        }
        return _MAP.get(liqpay_status, 'pending')
