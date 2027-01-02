"""Admin changelists must not run extra queries per row (01-Q5)."""
from datetime import date, timedelta

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from deals.models import Deal
from favorites.models import Favorite
from feedback.models import ContactMessage
from leads.models import Lead, LeadCommission, LeadExportLog
from local_listings.models import LocalListing, LocalListingImage, PendingLocalListingProxy
from messaging.models import Conversation, Message
from payments.models import Payment
from reports.models import Report
from services.models import Booking, BookingSlot, OpenRequest, ProProfile, ProReview, ServiceRequest
from tests.factories import (
    make_lead,
    make_listing,
    make_local_listing,
    make_offer,
    make_open_request,
    make_photo,
    make_pro,
    make_staff,
    make_user,
    make_vehicle,
)
from users.models import CustomUser, DealerApplication


def _lead(**kw):
    return make_lead(public_id=f'AFY-Q-{Lead.objects.count()}', **kw)


def _import_listing():
    return make_listing(make_vehicle(), make_user())


class AdminChangelistQueryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_staff(superuser=True)

    def setUp(self):
        self.client.force_login(self.admin)

    def _queries(self, url):
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return len(ctx)

    def assertConstantQueries(self, model, make_row):
        url = reverse(f'admin:{model._meta.app_label}_{model._meta.model_name}_changelist')
        make_row()
        self._queries(url)  # warm up per-process caches
        one = self._queries(url)
        for _ in range(4):
            make_row()
        self.assertEqual(model.objects.count(), 5)
        self.assertEqual(self._queries(url), one)

    def _conversation(self, local):
        listing = {'local_listing': make_local_listing(make_user())} if local else {
            'imported_listing': _import_listing()}
        return Conversation.objects.create(initiator=make_user(), **listing)

    def _alternating_conversation(self):
        return self._conversation(local=Conversation.objects.count() % 2 == 1)

    def test_conversations(self):
        self.assertConstantQueries(Conversation, self._alternating_conversation)

    def test_messages(self):
        def row():
            conversation = self._alternating_conversation()
            Message.objects.create(conversation=conversation, sender=conversation.initiator, text='Hi')

        self.assertConstantQueries(Message, row)

    def test_deals(self):
        self.assertConstantQueries(Deal, lambda: Deal.objects.create(
            listing=make_local_listing(make_user()), seller=make_user(), buyer=make_user()))

    def test_reports(self):
        def row():
            author = make_user()
            master = make_pro()
            request = ServiceRequest.objects.create(
                author=author, master=master, category=master.services.get().category, consent_at=timezone.now())
            review = ProReview.objects.create(request=request, quality=5, politeness=5, punctuality=5)
            Report.objects.create(reporter=make_user(), listing=make_local_listing(make_user()),
                                  reported_user=make_user(), pro_review=review, reason='fraud')

        self.assertConstantQueries(Report, row)

    def test_favorites(self):
        def row():
            if Favorite.objects.count() % 2:
                Favorite.objects.create(user=make_user(), local_listing=make_local_listing(make_user()))
            else:
                Favorite.objects.create(user=make_user(), imported_listing=_import_listing())

        self.assertConstantQueries(Favorite, row)

    def test_payments(self):
        self.assertConstantQueries(Payment, lambda: Payment.objects.create(
            user=make_user(), amount='100.00', purpose='promotion', order_id=f'q-{Payment.objects.count()}'))

    def test_lead_export_log(self):
        self.assertConstantQueries(LeadExportLog, lambda: LeadExportLog.objects.create(
            user=make_user(), channel='admin', row_count=1))

    def test_lead_commissions(self):
        self.assertConstantQueries(LeadCommission, lambda: LeadCommission.objects.create(
            lead=_lead(), deal_date=date(2026, 1, 10), deal_amount='1000', commission_due='100',
            deal_currency='USD', commission_currency='USD'))

    def test_leads(self):
        first = _lead()
        url = reverse('admin:leads_lead_changelist')
        self._queries(url)
        one = self._queries(url)
        for _ in range(4):
            _lead(duplicate_of=first, user=make_user(), assigned_to=make_user())
        self.assertEqual(Lead.objects.count(), 5)
        self.assertEqual(self._queries(url), one)

    def _assert_page_is_constant(self, model, make_row, existing=0):
        """assertConstantQueries for a table that already holds rows (the staff member of setUpTestData)."""
        url = reverse(f'admin:{model._meta.app_label}_{model._meta.model_name}_changelist')
        make_row()
        self._queries(url)
        one = self._queries(url)
        for _ in range(4):
            make_row()
        self.assertEqual(model.objects.count(), existing + 5)
        self.assertEqual(self._queries(url), one)

    def test_users(self):
        self._assert_page_is_constant(CustomUser, make_user, existing=1)

    def test_pro_profiles(self):
        self.assertConstantQueries(ProProfile, lambda: make_pro(status='moderation', submitted_at=timezone.now()))

    def test_dealer_applications(self):
        self.assertConstantQueries(DealerApplication, lambda: DealerApplication.objects.create(
            user=make_user(), company_name='Авто', full_name='Іван', contact_phone='+380501234567',
            reviewed_by=make_user(), agreed_to_processing_at=timezone.now()))

    def _listing_with_photo(self, status):
        listing = make_local_listing(make_user(), status=status)
        LocalListingImage.objects.create(listing=listing, image=make_photo())

    def test_local_listings(self):
        self.assertConstantQueries(LocalListing, lambda: self._listing_with_photo(LocalListing.Status.ACTIVE))

    def test_moderation_queue(self):
        self.assertConstantQueries(
            PendingLocalListingProxy, lambda: self._listing_with_photo(LocalListing.Status.PENDING))

    def test_open_requests(self):
        self.assertConstantQueries(OpenRequest, lambda: make_offer(make_open_request()))

    def test_bookings(self):
        def row():
            start = timezone.now() + timedelta(days=1)
            slot = BookingSlot.objects.create(master=make_pro(), starts_at=start, ends_at=start + timedelta(hours=1))
            Booking.objects.create(slot=slot, client=make_user())

        self.assertConstantQueries(Booking, row)

    def test_contact_messages(self):
        self.assertConstantQueries(ContactMessage, lambda: ContactMessage.objects.create(
            name='Олена', reply_to='a@client.test', text='Питання', user=make_user(), consent_at=timezone.now()))
