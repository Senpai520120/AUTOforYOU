"""Deletes e2e test data (task 0.4).

Touches ONLY users @e2e.test (and their data by cascade) and records
with the prefix [E2E] / E2E. Works only when E2E_SEED_ALLOWED=true.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from users.management.commands.e2e_seed import (
    E2E_CONTAINER_PREFIX,
    E2E_DOMAIN,
    E2E_PAYMENT_PREFIX,
    E2E_PREFIX,
    E2E_VIN_PREFIX,
    require_e2e_allowed,
)


class Command(BaseCommand):
    help = 'Удаляет пользователей @e2e.test и записи с префиксом [E2E] (только E2E_SEED_ALLOWED=true).'

    def handle(self, *args, **options):
        require_e2e_allowed()
        from content.models import BlogPost
        from deals.models import Deal
        from landings.models import AdLandingPage, ModelLandingPage
        from listings.models import Listing
        from local_listings.models import LocalListing
        from messaging.models import Conversation
        from payments.models import Payment
        from pricing.models import BrokerServiceFee, RepairCostRange, UaDeliveryRate, UsLandRoute, UsStateRegion
        from reports.models import Report
        from services.models import OpenRequest, ServiceRequest
        from shipments.models import Shipment
        from vehicles.models import Vehicle

        User = get_user_model()
        user_ids = list(User.objects.filter(email__iendswith=E2E_DOMAIN).values_list('pk', flat=True))

        def ids(model, cond):
            return list(model.objects.filter(cond).values_list('pk', flat=True).distinct())

        with transaction.atomic():
            # Order: dependents before owners. Deal.listing and Report.listing are PROTECT (4.3a),
            # so deals and reports of e2e listings go first; region/city (PROTECT) are kept.
            e2e_local = Q(listing__owner_id__in=user_ids) | Q(listing__description__startswith=E2E_PREFIX)
            plan = (
                # Payment.user is SET_NULL: without this the rows would survive the users (4.9)
                (Payment, Q(order_id__startswith=E2E_PAYMENT_PREFIX) | Q(user_id__in=user_ids)),
                (Deal, e2e_local | Q(buyer_id__in=user_ids) | Q(seller_id__in=user_ids)),
                # Report.conversation is RESTRICT (9.26): complaints about a dialog go before the dialog.
                (Report, e2e_local | Q(reporter_id__in=user_ids) | Q(reported_user_id__in=user_ids)
                 | Q(conversation__initiator_id__in=user_ids) | Q(conversation__participants__in=user_ids)),
                (Conversation, Q(initiator_id__in=user_ids) | Q(participants__in=user_ids)),
                (Listing, Q(seller_id__in=user_ids) | Q(vehicle__vin__startswith=E2E_VIN_PREFIX)),
                (Shipment, Q(container_no__startswith=E2E_CONTAINER_PREFIX)),
                (LocalListing, Q(owner_id__in=user_ids) | Q(description__startswith=E2E_PREFIX)),
                (Vehicle, Q(vin__startswith=E2E_VIN_PREFIX)),
                # Reports on master reviews are PROTECT too, and both ends of a request (9.63).
                (Report, Q(pro_review__request__author_id__in=user_ids)
                 | Q(pro_review__request__master__user_id__in=user_ids)),
                # OpenRequest.author is PROTECT; its offers cascade (9.70).
                (OpenRequest, Q(author_id__in=user_ids)),
                (ServiceRequest, Q(author_id__in=user_ids) | Q(master__user_id__in=user_ids)),
                (User, Q(pk__in=user_ids)),
                # Demo calculator tariffs from e2e_seed (2.7): otherwise they keep the demo banner on the stand
                (UaDeliveryRate, Q(destination__startswith=E2E_PREFIX)),
                (BrokerServiceFee, Q(title__startswith=E2E_PREFIX)),
                (RepairCostRange, Q(damage_type__startswith=E2E_PREFIX)),
                (UsStateRegion, Q(region__startswith='e2e-')),
                (UsLandRoute, Q(auction_location__startswith='e2e-')),
                (AdLandingPage, Q(title__startswith=E2E_PREFIX)),
                (BlogPost, Q(title__startswith=E2E_PREFIX)),
                (ModelLandingPage, Q(make__startswith=E2E_PREFIX)),
            )
            counts = {}
            for model, cond in plan:
                pks = ids(model, cond)
                model.objects.filter(pk__in=pks).delete()
                counts[model._meta.label] = len(pks)

        self.stdout.write('E2E cleanup: deleted')
        for label, n in counts.items():
            self.stdout.write(f'  {label}: {n}')
