"""Helpers for the pricing tests."""
from unittest import mock

# Cache invalidation goes through transaction.on_commit, and TestCase wraps the test in a transaction
# that is never committed. Tests that check the cache reset itself run the deferred call at once.
# The «only after commit» behaviour is checked by CacheInvalidateOnCommitTests (captureOnCommitCallbacks).
cache_invalidation_immediate = mock.patch(
    'pricing.cache.transaction.on_commit', new=lambda func, *a, **kw: func(),
)
