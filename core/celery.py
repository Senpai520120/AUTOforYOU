import os
import time

from celery import Celery
from celery.signals import beat_init, before_task_publish, worker_process_init

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')

app = Celery('autoforyou')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
# Not imported in AppConfig.ready(): it loads aiogram (about 130 MB) into every process, the web workers included.
app.autodiscover_tasks(['telegram_bot'], related_name='ad_tasks')


# Мониторинг ошибок (7.6): в каждом процессе воркера и в beat. Пустой SENTRY_DSN - выключен.
@worker_process_init.connect
def _init_monitoring_worker(**kwargs):
    from core.monitoring import init_monitoring
    init_monitoring('celery')


@beat_init.connect
def _init_monitoring_beat(**kwargs):
    from core.monitoring import init_monitoring
    init_monitoring('celery')


# The watchdog measures its own wait in the queue (9.34). Connected here: beat publishes it.
@before_task_publish.connect(sender='core.tasks.run_watchdog')
def _stamp_enqueue_time(headers=None, **kwargs):
    headers['enqueued_at'] = time.time()
