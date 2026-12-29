"""Single point of sending messages to Telegram for applications (a thin wrapper over the adapter in
`provider.py`)."""
from .provider import SendResult, get_telegram_provider

__all__ = ['SendResult', 'send_message']


def send_message(chat_id, text, buttons=None, parse_mode='HTML', demo_body=None) -> SendResult:
    """Sends a message via the adapter. Not configured/off -> SendResult(ok=False, reason='not_configured').
    Network error -> ConnectionError (for retry), TelegramRetryAfter is propagated;
    other API errors -> SendResult(ok=False, reason=<class>)."""
    return get_telegram_provider().send_message(chat_id, text, buttons=buttons, parse_mode=parse_mode,
                                                 demo_body=demo_body)
