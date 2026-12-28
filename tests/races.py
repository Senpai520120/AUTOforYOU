"""Real two-connection races for PostgreSQL. On SQLite `select_for_update` locks nothing."""
import threading
import time
from unittest import mock

from django.db import connection, connections

WAIT_SECONDS = 20


def overtaken(pause_at, first, second):
    """Runs `second` in another connection while `first` is inside its transaction; returns both results.

    `pause_at` is the dotted name of something `first` calls after its writes and before the commit. `first`
    goes on only when `second` waits for a lock or is done, so the outcome does not depend on timing.
    """
    outcome = {}
    module, _, name = pause_at.rpartition('.')
    original = getattr(__import__(module, fromlist=[name]), name)

    def run_second():
        try:
            outcome['result'] = second()
        except Exception as exc:  # raised again in the main thread
            outcome['error'] = exc
        finally:
            connections.close_all()

    thread = threading.Thread(target=run_second, daemon=True)

    def pause(*args, **kwargs):
        if thread.ident is None:  # the second one may call the same function
            thread.start()
            _wait_until_blocked_or_done(thread)
        return original(*args, **kwargs)

    with mock.patch(pause_at, pause):
        first_result = first()
        thread.join(WAIT_SECONDS)
    if thread.is_alive() or thread.ident is None:
        raise AssertionError('the second request did not start or did not finish')
    if 'error' in outcome:
        raise outcome['error']
    return first_result, outcome['result']


def _wait_until_blocked_or_done(thread):
    deadline = time.monotonic() + WAIT_SECONDS
    while thread.is_alive():
        with connection.cursor() as cursor:
            # pg_stat_activity is remembered until the end of the transaction: a second connection opened after the
            # first look would never be seen.
            cursor.execute('SELECT pg_stat_clear_snapshot()')
            cursor.execute(
                'SELECT EXISTS (SELECT 1 FROM pg_locks l JOIN pg_stat_activity a USING (pid) '
                'WHERE NOT l.granted AND a.datname = current_database())')
            if cursor.fetchone()[0]:
                return
        if time.monotonic() > deadline:
            raise AssertionError('the second request neither waited for a lock nor finished')
        time.sleep(0.02)
