"""Calculator extension points (2.6, step 13).

The calculation counter is written at creation time, not from the Calculation table: cleaning
anonymous calculations (pricing.tasks.purge_anonymous_calculations) does not reduce the statistics.
Storage and record_metric are in metrics (8.7); a failed write does not break the calculation.
No personal data or IP is passed.
"""
import logging

logger = logging.getLogger(__name__)


def on_calculation_saved(calculation) -> None:
    try:
        from metrics.models import MetricKey
        from metrics.services import record_metric
        record_metric(MetricKey.CALCULATION)
    except Exception:
        logger.warning('pricing.hooks: не вдалося записати лічильник розрахунків', exc_info=True)
