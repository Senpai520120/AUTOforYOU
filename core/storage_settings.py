"""Media and static storage settings (task 7.2, 01-C1, 12-C6).

A pure function without Django: settings.py does `globals().update(build_storage_settings(...))`,
tests call it with any set of variables.

- Without S3 variables: both storages are local (dev and a server without S3).
- S3_BUCKET_NAME + AWS_ACCESS_KEY_ID + AWS_SECRET_ACCESS_KEY: media in S3/R2 (`STORAGES['default']`),
  static files stay local (nginx serves them from the volume).
- MEDIA_URL: CDN domain (S3_CUSTOM_DOMAIN / AWS_S3_CUSTOM_DOMAIN) → for R2/MinIO (S3_ENDPOINT_URL)
  the link is given by storage.url() (signed URLs) → the amazonaws template only for AWS without an endpoint.
- AWS without S3_ENDPOINT_URL: regional AWS_S3_ENDPOINT_URL + virtual addressing, otherwise signed
  URLs go to the global host and a bucket outside us-east-1 answers 400 (region is wrong).
"""
import os
import re
from collections.abc import Mapping

LOCAL_MEDIA = 'django.core.files.storage.FileSystemStorage'
LOCAL_STATIC = 'django.contrib.staticfiles.storage.StaticFilesStorage'
S3_MEDIA = 'storages.backends.s3boto3.S3Boto3Storage'
AWS_REGION_RE = re.compile(r'[a-z]{2}(-[a-z]+)+-\d')  # eu-central-1, us-gov-west-1


def build_storage_settings(env: Mapping, base_dir) -> dict:
    bucket = env.get('S3_BUCKET_NAME', '')
    key = env.get('AWS_ACCESS_KEY_ID', '')
    secret = env.get('AWS_SECRET_ACCESS_KEY', '')
    use_s3 = bool(bucket and key and secret)

    result = {
        'USE_S3': use_s3,
        # MEDIA_ROOT is always set: local files (e2e, sanitize_existing_images) and with S3 as well.
        'MEDIA_ROOT': os.path.join(base_dir, 'media'),
        'STATIC_URL': '/static/',
        'STATIC_ROOT': os.path.join(base_dir, 'staticfiles'),
        'STORAGES': {
            'default': {'BACKEND': S3_MEDIA if use_s3 else LOCAL_MEDIA},
            'staticfiles': {'BACKEND': LOCAL_STATIC},
        },
    }
    if not use_s3:
        result['MEDIA_URL'] = '/media/'
        return result

    region = env.get('S3_REGION', '').strip() or 'eu-central-1'
    endpoint = env.get('S3_ENDPOINT_URL', '')
    if not endpoint and not AWS_REGION_RE.fullmatch(region):
        # The region becomes a part of the AWS host name: `auto` (fine for R2) would break every upload silently.
        raise ValueError(f'S3_REGION={region!r} is not an AWS region. For R2/MinIO also set S3_ENDPOINT_URL.')
    custom_domain = (env.get('S3_CUSTOM_DOMAIN', '') or env.get('AWS_S3_CUSTOM_DOMAIN', '')).strip().strip('/')
    result.update({
        'AWS_ACCESS_KEY_ID': key,
        'AWS_SECRET_ACCESS_KEY': secret,
        'AWS_STORAGE_BUCKET_NAME': bucket,
        'AWS_S3_REGION_NAME': region,
        'AWS_S3_FILE_OVERWRITE': False,
        'AWS_DEFAULT_ACL': 'private',
        'AWS_QUERYSTRING_AUTH': True,          # signed URLs (private bucket)
        'AWS_S3_SIGNATURE_VERSION': 's3v4',
    })
    if endpoint:
        result['AWS_S3_ENDPOINT_URL'] = endpoint  # Cloudflare R2 / MinIO
    else:
        # AWS: without a regional endpoint signed URLs go to the global host, and a bucket outside us-east-1
        # answers 400 AuthorizationQueryParametersError. For a custom domain on AWS this is also safe:
        # the domain affects only the links, the endpoint is needed for uploads and signing.
        result['AWS_S3_ENDPOINT_URL'] = f'https://s3.{region}.amazonaws.com'
        result['AWS_S3_ADDRESSING_STYLE'] = 'virtual'
    if custom_domain:
        # Public domain of the bucket (CDN, R2 custom domain): links without a signature.
        result['AWS_S3_CUSTOM_DOMAIN'] = custom_domain
        result['AWS_QUERYSTRING_AUTH'] = False
        result['MEDIA_URL'] = f'https://{custom_domain}/'
    elif endpoint:
        # R2/MinIO without a public domain: the URL is built by storage.url() (signed), not by the amazonaws template.
        result['MEDIA_URL'] = '/media/'
    else:
        result['MEDIA_URL'] = f'https://{bucket}.s3.{region}.amazonaws.com/'
    return result
