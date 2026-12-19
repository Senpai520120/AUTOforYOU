"""Fiscalization extension point (task 4.1, priority "Growth"): only the interface, real PRRO is not implemented.

`FISCAL_MODE=off` (default) selects the no-op provider. A real adapter (PRRO) is added later and registered in
`get_fiscal_provider`; the call site is `payments.services.apply_payment_effect`, once after the effect is applied.
"""
from django.conf import settings


class FiscalizationProvider:
    """Interface of a fiscal receipt provider (PRRO adapter)."""

    def on_payment_applied(self, payment) -> None:
        raise NotImplementedError


class NoopFiscalizationProvider(FiscalizationProvider):
    """FISCAL_MODE=off: does nothing."""

    def on_payment_applied(self, payment) -> None:
        return None


def get_fiscal_provider() -> FiscalizationProvider:
    mode = str(getattr(settings, 'FISCAL_MODE', 'off') or 'off').strip().lower()
    if mode == 'off':
        return NoopFiscalizationProvider()
    # No real adapter yet: an unknown mode must not break payments, so it falls back to the no-op provider.
    return NoopFiscalizationProvider()
