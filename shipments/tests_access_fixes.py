"""Other people's cars in a shared container, and the status field of the admin form."""
from django.test import TestCase
from rest_framework.test import APITestCase

from tests.factories import make_admin_role, make_staff, make_user, make_vehicle
from tests.test_uploads import admin_form_data
from vehicles.models import VehicleImage

from .models import Shipment


class SharedContainerTests(APITestCase):
    def setUp(self):
        self.client_user = make_user()
        self.shipment = Shipment.objects.create(container_no='MSCU7654321')
        self.shipment.watchers.add(self.client_user)
        self._add_car()

    def _add_car(self):
        car = make_vehicle(lot_number='55501')
        VehicleImage.objects.create(vehicle=car, source_url='https://img.example.com/1.jpg')
        self.shipment.vehicles.add(car)
        return car

    def _cars(self, user):
        self.shipment.watchers.add(user)
        self.client.force_authenticate(user)
        return self.client.get(f'/api/v1/shipments/{self.shipment.pk}/').data['vehicles']

    def test_client_sees_the_only_car_in_full(self):
        [car] = self._cars(self.client_user)
        self.assertEqual((car['lot_number'], len(car['images'])), ('55501', 1))
        self.assertTrue(car['vin'])

    def test_client_does_not_see_identifiers_in_a_shared_container(self):
        self._add_car()
        cars = self._cars(self.client_user)
        self.assertEqual([(c['vin'], c['lot_number'], c['images']) for c in cars], [(None, None, [])] * 2)
        self.assertEqual(cars[0]['make'], 'Toyota')

    def test_client_does_not_see_identifiers_when_another_client_watches_the_container(self):
        self.shipment.watchers.add(make_user())
        [car] = self._cars(self.client_user)
        self.assertEqual((car['vin'], car['lot_number'], car['images']), (None, None, []))

    def test_a_broker_watcher_does_not_hide_the_car_from_the_only_client(self):
        for user in (make_user(role='broker'), make_staff(), make_admin_role()):
            self.shipment.watchers.add(user)
        [car] = self._cars(self.client_user)
        self.assertEqual((car['lot_number'], len(car['images'])), ('55501', 1))
        self.assertTrue(car['vin'])

    def test_staff_brokers_and_admins_see_every_car(self):
        self._add_car()
        for user in (make_staff(), make_user(role='broker'), make_admin_role()):
            with self.subTest(role=user.role, staff=user.is_staff):
                cars = self._cars(user)
                self.assertTrue(all(c['vin'] and c['lot_number'] and c['images'] for c in cars))


class AdminStatusTests(TestCase):
    def setUp(self):
        self.client.force_login(make_staff(superuser=True))
        self.shipment = Shipment.objects.create(container_no='MSCU0000001', status=Shipment.Status.IN_OCEAN)
        self.url = f'/admin/shipments/shipment/{self.shipment.pk}/change/'

    def _save(self, **changes):
        page = self.client.get(self.url)
        data = admin_form_data(page.context['adminform'].form, page.context['inline_admin_formsets'])
        data.update(changes)
        response = self.client.post(self.url, data)
        self.shipment.refresh_from_db()
        return response

    def test_backward_status_is_refused(self):
        response = self._save(status='loading')
        self.assertContains(response, 'Не можна змінити статус')
        self.assertEqual((self.shipment.status, self.shipment.events.count()), ('in_ocean', 0))

    def test_next_status_records_one_event(self):
        self.assertEqual(self._save(status='at_eu_port').status_code, 302)
        self.assertEqual([e.status for e in self.shipment.events.all()], ['at_eu_port'])

    def test_saving_without_a_change_is_allowed(self):
        self.assertEqual(self._save().status_code, 302)
        self.assertEqual(self.shipment.events.count(), 0)

    def test_status_with_its_own_event_makes_no_second_one(self):
        self.assertEqual(self._save(status='at_eu_port', **{'events-0-status': 'at_eu_port'}).status_code, 302)
        self.assertEqual([e.status for e in self.shipment.events.all()], ['at_eu_port'])
