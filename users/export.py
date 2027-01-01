"""Export "My data" (task 1.8): all the user's data in one JSON.

Only the records of the user themself. Counterparties (the correspondent, the other side of a deal,
the author of a review, the one a complaint is about) — only by display name, without email and phone.
Service fields of the broker/moderator and raw responses of the payment service are not exported.
A new model with user data — a new section here (the list is checked against the policy, 1.12).
"""
from django.utils import timezone

from .display import public_display_name

EXPORT_FORMAT_VERSION = 1


def _rows(qs, *fields):
    return list(qs.values(*fields))


def _listing_title(listing):
    if listing is None:
        return ''
    return f'{listing.make} {listing.model} {listing.year}'


def _vehicle_title(listing):
    if listing is None:
        return ''
    v = listing.vehicle
    return f'{v.make} {v.model} {v.year}'


def _profile(user):
    return {
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'phone': user.phone,
        'avatar': user.avatar.url if user.avatar else '',
        'role': user.role,
        'is_verified_dealer': user.is_verified_dealer,
        'is_partner_dealer': user.is_partner_dealer,
        'account_types': user.account_types,
        'import_regions': user.import_regions,
        'is_email_verified': user.is_email_verified,
        'telegram_linked': user.telegram_id is not None,
        'verified_phone': user.verified_phone or '',
        'phone_verified_at': user.phone_verified_at,
        'created_at': user.created_at,
        'agreed_to_terms_at': user.agreed_to_terms_at,
        'deletion_scheduled_at': user.deletion_scheduled_at,
        # Source of the first visit (2.14) — to the user, their own.
        'first_touch_utm': user.first_touch_utm,
        'first_touch_referrer': user.first_touch_referrer,
        'first_touch_entry_url': user.first_touch_entry_url,
    }


def _dealer_page(user):
    from local_listings.models import DealerPage

    page = DealerPage.objects.filter(user=user).select_related('city').first()
    if page is None:
        return None
    return {
        'name': page.name, 'description': page.description, 'city': page.city.name if page.city else '',
        'address': page.address, 'working_hours': page.working_hours,
        'logo': page.logo.url if page.logo else '', 'slug': page.slug, 'status': page.status,
        'moderation_comment': page.moderation_comment, 'submitted_at': page.submitted_at,
        'created_at': page.created_at,
    }


def _local_listings(user):
    from local_listings.models import LocalListing

    result = []
    qs = LocalListing.objects.filter(owner=user).select_related('region', 'city').prefetch_related('images')
    for ll in qs.order_by('pk'):
        result.append({
            'id': ll.pk, 'make': ll.make, 'model': ll.model, 'year': ll.year,
            'mileage_km': ll.mileage_km, 'engine_cc': ll.engine_cc, 'fuel_type': ll.fuel_type,
            'transmission': ll.transmission, 'body_type': ll.body_type, 'doors': ll.doors, 'condition': ll.condition,
            'price': ll.price, 'currency': ll.currency, 'price_type': ll.price_type,
            'region': ll.region.name, 'city': ll.city.name, 'description': ll.description,
            'status': ll.status, 'seller_type': ll.seller_type, 'contact_phone': ll.contact_phone,
            'vin': ll.vin, 'show_vin': ll.show_vin, 'plate_number': ll.plate_number, 'show_plate': ll.show_plate,
            'import_origin': ll.import_origin, 'auction_history_url': ll.auction_history_url,
            'engine_power_hp': ll.engine_power_hp, 'was_taxi': ll.was_taxi, 'owners_count': ll.owners_count,
            'exchange': ll.exchange, 'exchange_note': ll.exchange_note,
            'rejection_reason': ll.rejection_reason, 'agreed_to_rules_at': ll.agreed_to_rules_at,
            'expires_at': ll.expires_at, 'promoted_until': ll.promoted_until,
            'created_at': ll.created_at, 'updated_at': ll.updated_at,
            'photos': [img.image.url if img.image else img.source_url for img in ll.images.all()],
        })
    return result


def _imported_listings(user):
    from listings.models import Listing

    return [
        {
            'id': lst.pk, 'vehicle': _vehicle_title(lst), 'vin': lst.vehicle.vin, 'price': lst.price,
            'currency': lst.currency, 'channel': lst.channel, 'status': lst.status,
            'created_at': lst.created_at,
        }
        for lst in Listing.objects.filter(seller=user).select_related('vehicle').order_by('pk')
    ]


def _conversations(user):
    from django.urls import reverse

    from messaging.direct import SUBJECT, identity
    from messaging.models import Conversation
    from messaging.services import hidden_reads_since

    qs = (
        Conversation.objects.filter(participants=user)
        .select_related('local_listing', 'imported_listing__vehicle')
        .prefetch_related('participants__pro_profile', 'messages__sender__pro_profile', 'messages__images')
        .order_by('pk')
    )
    result = []
    for conv in qs:
        hidden_since = hidden_reads_since(user, conv)
        if conv.direct_key:
            subject = SUBJECT
        elif conv.local_listing_id:
            subject = _listing_title(conv.local_listing)
        elif conv.imported_listing_id:
            subject = _vehicle_title(conv.imported_listing)
        else:
            subject = ''
        result.append({
            'id': conv.pk,
            'subject': subject,
            'with': [identity(conv, p)[0] for p in conv.participants.all() if p.pk != user.pk],
            'messages': [
                {
                    'from': 'я' if m.sender_id == user.pk else identity(conv, m.sender)[0],
                    'text': m.text, 'created_at': m.created_at,
                    # private files: the link works for the signed-in participant
                    'photos': [reverse('msg-photo', args=[image.pk]) for image in m.images.all()],
                    # as in the dialog itself: no read marks from someone who has blocked the user since
                    'read_at': None if hidden_since and m.sender_id == user.pk and m.read_at
                    and m.read_at >= hidden_since else m.read_at,
                }
                for m in conv.messages.all()
            ],
        })
    return result


def _direct_messages_choice(user):
    from messaging.models import MessagingPreference

    return MessagingPreference.objects.filter(user=user).values_list('direct_messages', flat=True).first()


def _blocked_users(user):
    from messaging.direct import name_for
    from messaging.models import ContactBlock

    # Own blocks only: who has blocked this user is the other person's data.
    qs = ContactBlock.objects.filter(blocker=user).select_related('blocked').order_by('pk')
    return [{'user': name_for(user, b.blocked), 'created_at': b.created_at} for b in qs]


def _account_blocks(user):
    from .models import UserBlock

    # Who blocked is staff data; a reason written before reasons were shown to people stays internal.
    return [
        {'blocked_at': b.blocked_at, 'expires_at': b.expires_at, 'unblocked_at': b.unblocked_at,
         'reason': b.reason if b.reason_shown else ''}
        for b in UserBlock.objects.filter(user=user).order_by('pk')
    ]


def _phone_views(user):
    """Which sellers' phones the user has revealed; the numbers themselves are the other side's data."""
    from local_listings.models import ContactView, DealerContactView
    from services.models import ProContactView

    ads = ContactView.objects.filter(user=user).select_related('listing').order_by('pk')
    salons = DealerContactView.objects.filter(user=user).select_related('page').order_by('pk')
    masters = ProContactView.objects.filter(user=user).select_related('profile').order_by('pk')
    return [
        *({'of': _listing_title(view.listing), 'created_at': view.created_at} for view in ads),
        *({'of': view.page.name, 'created_at': view.created_at} for view in salons),
        *({'of': view.profile.display_name, 'created_at': view.created_at} for view in masters),
    ]


def _deals(user):
    from django.db.models import Q

    from deals.models import Deal

    qs = (
        Deal.objects.filter(Q(seller=user) | Q(buyer=user))
        .select_related('listing', 'seller', 'buyer').order_by('pk')
    )
    result = []
    for deal in qs:
        as_seller = deal.seller_id == user.pk
        other = deal.buyer if as_seller else deal.seller
        result.append({
            'id': deal.pk, 'role': 'seller' if as_seller else 'buyer',
            'counterparty': public_display_name(other), 'listing': _listing_title(deal.listing),
            'status': deal.status, 'created_at': deal.created_at, 'confirmed_at': deal.confirmed_at,
        })
    return result


def _reviews(user):
    from deals.models import Review

    written = [
        {'deal_id': r.deal_id, 'about': public_display_name(r.target), 'rating': r.rating,
         'text': r.text, 'created_at': r.created_at}
        for r in Review.objects.filter(author=user).select_related('target').order_by('pk')
    ]
    received = [
        {'deal_id': r.deal_id, 'author': public_display_name(r.author), 'rating': r.rating,
         'text': r.text, 'created_at': r.created_at}
        for r in Review.objects.filter(target=user).select_related('author').order_by('pk')
    ]
    return written, received


def _reports_filed(user):
    from messaging.direct import identity
    from reports.models import Report

    return [
        {
            'id': r.pk, 'listing_id': r.listing_id, 'pro_review_id': r.pro_review_id,
            'open_request_id': r.open_request_id,
            'conversation_id': r.conversation_id,
            # a complaint from a dialog names the person as the dialog did (9.71)
            'about_user': '' if not r.reported_user_id
            else identity(r.conversation, r.reported_user)[0] if r.conversation
            else public_display_name(r.reported_user),
            'reason': r.reason, 'comment': r.comment, 'status': r.status, 'created_at': r.created_at,
        }
        for r in Report.objects.filter(reporter=user)
        .select_related('reported_user__pro_profile', 'conversation').order_by('pk')
    ]


def build_user_export(user) -> dict:
    from favorites.models import Favorite, PriceDropNotice
    from feedback.models import ContactMessage
    from leads.models import Lead, LeadReminder
    from local_listings.models import DealerFeed, DealerFeedRun, DealerSubscription
    from notifications.models import DeferredMessage, DeliveryLog, EmailUnsubscribe, Notification
    from notifications.preferences import get_settings
    from payments.models import Payment
    from pricing.models import Calculation
    from saved_searches.models import LotAlert, SavedSearch
    from services.account import export_services_data

    from .models import (
        ConsentRecord,
        DealerApplication,
        EmailChangeRequest,
        EmailChangeUndo,
        ExternalIdentity,
        TrustedShop,
        UserSession,
    )

    reviews_written, reviews_received = _reviews(user)
    return {
        'format_version': EXPORT_FORMAT_VERSION,
        'exported_at': timezone.now(),
        'profile': _profile(user),
        'email_change_requests': _rows(EmailChangeRequest.objects.filter(user=user), 'new_email', 'created_at'),
        'previous_emails': _rows(EmailChangeUndo.objects.filter(user=user).order_by('pk'), 'old_email', 'created_at'),
        'sign_in_providers': _rows(
            ExternalIdentity.objects.filter(user=user).order_by('pk'), 'provider', 'created_at',
        ),
        'sessions': _rows(UserSession.objects.filter(user=user).order_by('pk'), 'device', 'last_seen_at'),
        'consents': _rows(
            ConsentRecord.objects.filter(user=user).order_by('given_at', 'pk'),
            'document', 'doc_version', 'given_at', 'method', 'lead_public_id', 'partner_name',
        ),
        'trusted_shops': _rows(
            TrustedShop.objects.filter(owner=user).order_by('pk'),
            'name', 'type', 'contacts', 'rating', 'notes', 'created_at', 'updated_at',
        ),
        'dealer_applications': _rows(
            DealerApplication.objects.filter(user=user).order_by('pk'),
            'company_name', 'full_name', 'contact_phone', 'documents', 'status', 'review_notes',
            'agreed_to_processing_at', 'created_at', 'reviewed_at',
        ),
        'dealer_packages': _rows(
            DealerSubscription.objects.filter(user=user).order_by('pk'),
            'plan_name', 'price_uah', 'max_active_listings', 'starts_at', 'ends_at', 'created_at',
        ),
        'dealer_feed': _rows(
            DealerFeed.objects.filter(user=user), 'url', 'submit_new', 'confirmed_at', 'paused', 'created_at',
        ),
        'dealer_feed_runs': _rows(
            DealerFeedRun.objects.filter(feed__user=user).order_by('pk'),
            'started_at', 'finished_at', 'trigger', 'status', 'error', 'total', 'created', 'updated', 'hidden',
            'submitted', 'waiting_photos', 'problems', 'row_errors',
        ),
        'calculations': _rows(
            Calculation.objects.filter(user=user).order_by('pk'),
            'id', 'inputs_snapshot', 'breakdown', 'total_usd', 'total_uah', 'is_estimate', 'created_at',
        ),
        'watched_shipments': _rows(
            user.watched_shipments.order_by('pk'), 'container_no', 'status', 'eta', 'arrival_port_eu',
        ),
        'leads': _rows(
            Lead.objects.filter(user=user).order_by('pk'),
            'public_id', 'name', 'phone', 'email', 'contact_method', 'contact_handle', 'comment',
            'source', 'budget_usd', 'needed_when', 'city', 'vehicle_label', 'total_usd', 'total_uah',
            'status', 'consent_at', 'partner_name', 'partner_consent_at', 'created_at', 'updated_at',
        ),
        # Own call reminders of a broker. Notes of brokers are their working records and are not part of it.
        'lead_reminders': _rows(
            LeadReminder.objects.filter(author=user).order_by('pk'),
            'lead__public_id', 'remind_at', 'status', 'created_at',
        ),
        'contact_messages': _rows(
            ContactMessage.objects.filter(user=user).order_by('pk'),
            'name', 'reply_to', 'topic', 'text', 'status', 'consent_at', 'created_at',
        ),
        'dealer_page': _dealer_page(user),
        'local_listings': _local_listings(user),
        'imported_listings': _imported_listings(user),
        'favorites': _rows(
            Favorite.objects.filter(user=user).order_by('pk'),
            'local_listing_id', 'imported_listing_id', 'created_at',
        ),
        'price_drop_notices': _rows(
            PriceDropNotice.objects.filter(user=user).order_by('pk'), 'listing_id', 'created_at', 'sent_at',
        ),
        'saved_searches': _rows(
            SavedSearch.objects.filter(user=user).order_by('pk'),
            'name', 'kind', 'filters', 'notify', 'email', 'frequency', 'last_notified_at', 'created_at',
        ),
        'lot_alerts': _rows(
            LotAlert.objects.filter(user=user).order_by('pk'),
            'listing_id', 'search__name', 'created_at', 'sent_at',
        ),
        'notifications': _rows(
            Notification.objects.filter(user=user).order_by('pk'),
            'type', 'title', 'text', 'link', 'is_read', 'created_at',
        ),
        'email_unsubscribes': _rows(
            EmailUnsubscribe.objects.filter(user=user).order_by('pk'), 'kind', 'created_at',
        ),
        'notification_settings': get_settings(user),
        'deferred_messages': _rows(
            DeferredMessage.objects.filter(user=user).order_by('pk'),
            'channel', 'subject', 'text', 'send_after', 'created_at',
        ),
        'notification_deliveries': _rows(
            DeliveryLog.objects.filter(user=user).order_by('pk'), 'channel', 'group', 'status', 'created_at',
        ),
        'conversations': _conversations(user),
        'direct_messages_choice': _direct_messages_choice(user),
        'blocked_users': _blocked_users(user),
        'account_blocks': _account_blocks(user),
        'phone_views': _phone_views(user),
        'deals': _deals(user),
        'reviews_written': reviews_written,
        'reviews_received': reviews_received,
        'reports_filed': _reports_filed(user),
        **export_services_data(user),
        'payments': _rows(
            Payment.objects.filter(user=user).order_by('pk'),
            'order_id', 'amount', 'currency', 'description', 'purpose', 'status', 'created_at', 'updated_at',
        ),
    }
