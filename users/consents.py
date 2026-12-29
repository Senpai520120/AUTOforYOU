"""Consent journal (1.14): records consents with the current document versions from SiteSettings."""
import logging

from site_settings.models import SiteSettings

from .models import ConsentDocument, ConsentRecord

logger = logging.getLogger(__name__)


def record_consents(user, documents, method, lead=None, partner_name=''):
    """Writes one record per document. user=None for a guest. Call it inside
    transaction.atomic of the entity creation, so a rollback leaves no "dangling" records.
    Contact data and IP do not go into the record."""
    if user is not None and not getattr(user, 'is_authenticated', False):
        user = None
    version = SiteSettings.load().legal_docs_version
    if not version:
        logger.warning('consent.version_empty method=%s', method)
    records = []
    for doc in documents:
        ConsentDocument(doc)  # unknown document -> ValueError
        records.append(ConsentRecord(
            user=user, lead=lead, lead_public_id=lead.public_id if lead else '', document=doc, doc_version=version,
            partner_name=partner_name if doc == ConsentDocument.PARTNER_TRANSFER else '',
            method=method,
        ))
    return ConsentRecord.objects.bulk_create(records)
