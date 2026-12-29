"""One flag E2E_RELAX_THROTTLES instead of a set of THROTTLE_*_RATE in .env.e2e (task 9.58).

The whole Playwright set goes from one IP, and the production limits (calculator 30/hour, leads 5/hour, etc.)
give 429 in the middle of a run. The flag raises the DRF limits to `RELAXED_RATE`, but only if
`E2E_SEED_ALLOWED=true` is set at the same time (a sign of the test stack, the same one that allows
`e2e_seed`).

It does not touch the login block after failed attempts (`LOGIN_MAX_FAILURES`, `LOGIN_LOCKOUT_MINUTES`) nor
the
`client_errors` limit (its real 429 is checked by error-monitoring.spec.ts). `launch_check` on production
gives
an error if the flag is on (core/launch.py, check_flags).

Pure functions without Django: checked by tests without reloading settings.
"""
from collections.abc import Mapping

RELAXED_RATE = '100000/hour'
# Limits the flag does not touch: the real 429 checks rely on them.
KEEP_SCOPES = ('client_errors',)
_TRUE = ('true', '1', 'yes')


def _on(env: Mapping, name: str) -> bool:
    return str(env.get(name, '')).strip().lower() in _TRUE


def _seed_allowed(env: Mapping) -> bool:
    """Strictly as in e2e_seed (require_e2e_allowed): only 'true' (case and spaces do not matter), no '1' and
'yes'."""
    return str(env.get('E2E_SEED_ALLOWED', '')).strip().lower() == 'true'


def relax_requested(env: Mapping) -> bool:
    """The flag is on in the environment (even if it will be ignored). Needed by launch_check."""
    return _on(env, 'E2E_RELAX_THROTTLES')


def relax_rates(rates: Mapping, env: Mapping) -> tuple[dict, bool]:
    """(limits, whether the flag was applied). Without E2E_SEED_ALLOWED=true the limits stay the production
ones."""
    if relax_requested(env) and _seed_allowed(env):
        return {scope: (rate if scope in KEEP_SCOPES else RELAXED_RATE) for scope, rate in rates.items()}, True
    return dict(rates), False
