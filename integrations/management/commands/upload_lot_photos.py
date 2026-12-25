"""
Management command: upload_lot_photos

Переносит фото лотов из внешних URL (VehicleImage.source_url) в основное хранилище
(S3 или локально), заполняя поле VehicleImage.image.

Запускать ТОЛЬКО при наличии настроенного хранилища.
При USE_S3=False фото сохраняются в media/ локально (только для тестов).

Использование:
  python manage.py upload_lot_photos              # все фото без image
  python manage.py upload_lot_photos --limit 50   # первые 50
  python manage.py upload_lot_photos --dry-run     # показать что будет, не скачивать

Безопасность (задача 1.10, 03-S5): качаем только с хостов из LOT_PHOTO_ALLOWED_HOSTS
(и редиректы — тоже только туда, не больше 3), потоково с обрывом после лимита байт
UPLOAD_IMAGE_MAX_SIZE_MB; тип — по содержимому, EXIF снимается, имя — uuid (core/uploads.py).
Только https; хост (и после редиректа) не должен резолвиться в private/loopback/link-local/
reserved/multicast; общий дедлайн на фото. Сами проверки - core/safe_download.py.
Пустой LOT_PHOTO_ALLOWED_HOSTS — команда ничего не качает.

⚠ S3-перенос фото — промт 7. Для продакшена задать S3_BUCKET_NAME, AWS_ACCESS_KEY_ID,
  AWS_SECRET_ACCESS_KEY (и S3_REGION) в .env.
"""

import io

import httpx
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.safe_download import DownloadRejected, download_limited, make_client
from core.uploads import ImageUploadError, default_max_bytes, sanitize_image
from vehicles.models import VehicleImage


class Command(BaseCommand):
    help = 'Скачивает фото лотов из source_url и сохраняет в хранилище (S3 или local).'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=0, help='Максимум фото за один запуск (0=все)')
        parser.add_argument('--dry-run', action='store_true', help='Показать список без скачивания')

    def handle(self, *args, **options):
        from core.modules import module_enabled
        if not module_enabled('lots'):
            raise CommandError('Модуль лотів заморожено (LOTS_ENABLED=false). Перенесення фото вимкнено.')
        allowed_hosts = list(getattr(settings, 'LOT_PHOTO_ALLOWED_HOSTS', []) or [])
        if not allowed_hosts:
            self.stdout.write(self.style.WARNING(
                'Перенос фото лотов не настроено: LOT_PHOTO_ALLOWED_HOSTS пустой. Ничего не скачано.'
            ))
            return

        use_s3 = getattr(settings, 'USE_S3', False)
        storage_label = 'S3' if use_s3 else 'локальная папка media/'

        qs = VehicleImage.objects.filter(source_url__gt='', image='').order_by('id')
        limit = options['limit']
        if limit:
            qs = qs[:limit]

        total = qs.count()
        if total == 0:
            self.stdout.write(self.style.SUCCESS('Нет фото для переноса.'))
            return

        self.stdout.write(f'Найдено {total} фото для переноса → {storage_label}')

        if options['dry_run']:
            for img in qs:
                self.stdout.write(f'  [dry-run] #{img.pk}: {img.source_url}')
            return

        max_bytes = default_max_bytes()
        ok = 0
        fail = 0
        with make_client() as client:
            for img in qs:
                try:
                    data = download_limited(client, img.source_url, allowed_hosts, max_bytes)
                    content = sanitize_image(io.BytesIO(data), max_bytes=max_bytes)
                    img.image.save(content.name, content, save=True)
                    ok += 1
                    self.stdout.write(f'  ✓ #{img.pk} → {img.image.name}')
                except (DownloadRejected, ImageUploadError, httpx.HTTPError, OSError) as exc:
                    fail += 1
                    self.stdout.write(self.style.WARNING(f'  ✗ #{img.pk} {img.source_url}: {exc}'))

        style = self.style.SUCCESS if fail == 0 else self.style.WARNING
        self.stdout.write(style(f'Готово: {ok} успешно, {fail} ошибок.'))
