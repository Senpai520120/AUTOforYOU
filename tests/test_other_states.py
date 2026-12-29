"""A step allowed in one state is refused in every other one. Found by pairs of live mutants: only the allowed state was tested."""
from datetime import timedelta
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from deals.models import Deal
from local_listings import dealer_pages
from local_listings import services as ads
from local_listings.models import DealerPage, DealerPageStatus, LocalListing
from messaging.models import Conversation, Message
from payments import serializers as payment_serializers
from payments import services as payments
from payments.models import HELD_STATUSES, Payment
from services import feed, workflow
from services.models import ClientOutcome, FeedStatus, OfferStatus, ProStatus, RequestStatus, ServiceRequest
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_moderator, make_offer, make_open_request, make_pro, make_user
from users import export
from users.models import CustomUser
from users.services import revoke_role

Ad = LocalListing.Status


class AdTests(CleanCacheTestCase):
    def test_only_a_blocked_ad_is_unblocked(self):
        moderator = make_moderator()
        for status in set(Ad.values) - {Ad.BLOCKED}:
            ad = make_local_listing(make_user(), status=status, status_before_block=Ad.PENDING)
            with self.subTest(status=status):
                ads.unblock_listing(ad, moderator)
                ad.refresh_from_db()
                self.assertEqual(ad.status, status)

    def test_what_an_unblocked_ad_becomes(self):
        now, moderator = timezone.now(), make_moderator()
        old, later = now - timedelta(days=1), now + timedelta(days=9)
        for before, fields, banned, after in (
            (Ad.ACTIVE, {'moderated_at': old, 'expires_at': later}, False, Ad.ACTIVE), (Ad.ACTIVE, {'moderated_at': None, 'expires_at': later}, False, Ad.PENDING),
            (Ad.ACTIVE, {'moderated_at': old, 'expires_at': old}, False, Ad.EXPIRED), (Ad.ACTIVE, {'moderated_at': old, 'expires_at': later}, True, Ad.HIDDEN),
            (Ad.PENDING, {'moderated_at': None, 'expires_at': old}, False, Ad.PENDING), (Ad.HIDDEN, {'moderated_at': None, 'expires_at': old}, False, Ad.HIDDEN),
            (Ad.PENDING, {'moderated_at': None, 'expires_at': later}, True, Ad.PENDING), ('', {'moderated_at': None, 'expires_at': later}, False, Ad.HIDDEN),
        ):
            ad = make_local_listing(make_user(is_banned=banned), status=Ad.BLOCKED, status_before_block=before)
            LocalListing.objects.filter(pk=ad.pk).update(**fields)
            with self.subTest(before=before, fields=fields, banned=banned):
                ads.unblock_listing(ad, moderator)
                ad.refresh_from_db()
                self.assertEqual(ad.status, after)

    def test_an_old_sale_only(self):
        now = timezone.now()
        for status in Ad.values:
            with self.subTest(status=status):
                self.assertIs(ads.is_sold_noindex(LocalListing(status=status, sold_at=now - timedelta(days=5)), now, 1), status == Ad.SOLD)


class DealerPageTests(CleanCacheTestCase):
    def page(self, status):
        return DealerPage.objects.create(user=make_user(), name='x', status=status)

    def test_states(self):
        for status in DealerPageStatus.values:
            with self.subTest(status=status):
                if status != DealerPageStatus.MODERATION:
                    self.assertRaisesMessage(dealer_pages.TransitionError, 'на модерації', dealer_pages.publish, self.page(status))
                if status != DealerPageStatus.BLOCKED:
                    self.assertRaises(dealer_pages.TransitionError, dealer_pages.unblock, self.page(status))
                with patch('local_listings.dealer_pages.missing_fields', return_value=[]), patch('local_listings.dealer_pages._send_to_moderation') as sent:
                    dealer_pages.after_owner_edit(self.page(status))
                    self.assertIs(sent.called, status == DealerPageStatus.PUBLISHED)


class PaymentTests(SimpleTestCase):
    def test_words_about_a_payment(self):
        view, held = payment_serializers.PaymentHistorySerializer(), sorted(HELD_STATUSES)[0]
        for status in Payment.Status.values:
            unpaid = Payment(status=status, liqpay_status=payments.NOT_PAID)
            with self.subTest(status=status):
                self.assertIs(view.get_status_label(unpaid) == 'Не оплачено', status == Payment.Status.FAILED)
                self.assertIs(Payment(status=status, liqpay_status=held).is_held, status == Payment.Status.PENDING)
                with patch.object(payment_serializers.PaymentHistorySerializer, '_listing', return_value=1):
                    self.assertIs(view.get_can_repeat(unpaid), status == Payment.Status.FAILED)


class MasterTests(CleanCacheTestCase):
    def test_profile(self):
        for status in ProStatus.values:
            with self.subTest(status=status):
                if status != ProStatus.MODERATION:
                    self.assertRaisesMessage(workflow.TransitionError, 'на модерації', workflow.publish_profile, make_pro(status=status))
                if status != ProStatus.BLOCKED:
                    self.assertRaises(workflow.TransitionError, workflow.unblock_profile, make_pro(status=status))
                with patch('services.workflow.missing_fields', return_value=[]), patch('services.workflow._send_to_moderation') as sent:
                    workflow.after_owner_edit(make_pro(status=status), {'photos'})
                    self.assertIs(sent.called, status == ProStatus.PUBLISHED)

    def test_requests_of_the_feed(self):
        past = timezone.now() - timedelta(minutes=1)
        for status in set(FeedStatus.values) - {FeedStatus.OPEN}:
            closed = make_open_request(status=status, expires_at=past)
            with self.subTest(status=status):
                self.assertRaises(workflow.TransitionError, feed.close, closed.pk)
                with patch('services.feed.OpenRequest.objects.filter') as due:  # closed after the list was read
                    due.return_value.values_list.return_value = [closed.pk]
                    feed.expire_due(quiet=True)
                closed.refresh_from_db()
                self.assertEqual(closed.status, status)
        for status in set(OfferStatus.values) - {OfferStatus.ACTIVE}:
            offer = make_offer(make_open_request(), status=status)
            with self.subTest(offer=status):
                self.assertRaises(workflow.TransitionError, feed.withdraw_offer, offer.pk)

    def test_who_may_be_reviewed(self):
        long_ago, open_outcomes = timezone.now() - timedelta(days=9), [value for value in ClientOutcome.values if value != ClientOutcome.NOT_DONE]
        for status in RequestStatus.values:
            for outcome in ('', *open_outcomes):
                with self.subTest(status=status, outcome=outcome):
                    request = ServiceRequest(status=status, client_outcome=outcome, accepted_at=long_ago)
                    self.assertIs(request.can_be_reviewed, status in (RequestStatus.DONE, RequestStatus.DECLINED))
        self.assertIs(ServiceRequest(status=RequestStatus.CANCELLED, client_outcome=ClientOutcome.NOT_DONE, accepted_at=long_ago).can_be_reviewed, True)


class AccountTests(CleanCacheTestCase):
    def test_a_role_that_the_person_does_not_have(self):
        Role = CustomUser.Role
        for has in set(Role.values) - {Role.BROKER}:
            user = make_user(role=has)
            with self.subTest(has=has):
                self.assertIs(revoke_role(user, Role.BROKER), False)
                user.refresh_from_db()
                self.assertEqual(user.role, has)

    def test_own_side_of_a_copy_of_the_data(self):
        first, second, third = (make_user() for _ in range(3))
        dialogue = Conversation.objects.create(initiator=first)
        dialogue.participants.add(first, second, third)
        now = timezone.now()
        for number, sender in enumerate((first, second, third)):
            Message.objects.create(conversation=dialogue, sender=sender, text=str(number), read_at=now)
        ad = make_local_listing(second)
        Deal.objects.create(listing=ad, seller=second, buyer=first)
        Deal.objects.create(listing=make_local_listing(third), seller=third, buyer=second)
        for place, user in enumerate((first, second, third)):
            with self.subTest(place=place), patch('messaging.services.hidden_reads_since', return_value=now):
                rows = export._conversations(user)[0]['messages']
                rows.sort(key=lambda row: row['text'])
                self.assertEqual([row['from'] == 'я' for row in rows], [place == number for number in range(3)])
                self.assertEqual([row['read_at'] is None for row in rows], [place == number for number in range(3)])
        self.assertEqual([[deal['role'] for deal in export._deals(user)] for user in (first, second, third)], [['buyer'], ['seller', 'buyer'], ['seller']])
