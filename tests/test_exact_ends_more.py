"""The exact ends of limits in the import by link, the dealer's file, requests, pictures and the choice of rates."""
import io
import json
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from itertools import permutations
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.db.models import Q
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from PIL import Image

from core import uploads
from integrations import lot_collect, mvs
from integrations.models import MvsImport
from leads import services as leads
from leads.models import Lead, LeadReminder, LeadStatusChange, ReminderStatus
from local_listings import dealer_feed, link_import
from local_listings.models import DealerFeedRunStatus
from pricing import calculator
from telegram_bot import ad_text
from tests.base import CleanCacheTestCase
from tests.factories import make_broker, make_lead, make_user

DAY = date(2026, 1, 1)


def page(html, reader=None):
    return link_import._parse(reader or link_import._Reader(), html)


class PageTests(SimpleTestCase):
    def test_text_of_the_page(self):
        found = page('<title>T</title><h1>H</h1>out<main>a&amp;b<p>c</p><script>s</script><nav>n</nav></main>late'
                     '<script type="application/ld+json">{"a": 1}</script><script>x</script><main>d</main>')
        self.assertEqual((found.title, found.heading, found.ld), (['T'], ['H'], ['{"a": 1}']))
        self.assertEqual(''.join(found.text).split(), ['a&b', 'c', 'd'])
        self.assertIn('\n', found.text)
        self.assertNotIn('\n', page('<main><b>x</b></main>').text)

    def test_two_descriptions_for_search_engines_stay_apart(self):
        block = '<script type="application/ld+json">{}</script>'
        self.assertEqual(page(block * 3).ld, ['{}', '{}', '{}'])

    def test_text_of_a_post(self):
        text = '<div class="tgme_widget_message_text">a&amp;b<br><div>c</div>d</div>e<br><div>f</div>'
        self.assertEqual(''.join(page(f'<br>x{text}', link_import._Post()).text), 'a&b\ncd')

    def test_a_slow_page_is_read_in_part(self):
        part, limit = link_import.PARSE_PART, link_import.PARSE_SECONDS
        for passed, parts in ((limit - 1, 3), (limit, 3), (limit + 1, 1)):
            reader = MagicMock()
            with self.subTest(passed=passed), patch('local_listings.link_import.time.monotonic', side_effect=[100, *[100 + passed] * 3]):
                link_import._parse(reader, 'x' * (part * 2 + 1))
                self.assertEqual([len(call.args[0]) for call in reader.feed.call_args_list], [part, part, 1][:parts])

    def test_a_parser_that_gives_up(self):
        reader = MagicMock()
        reader.feed.side_effect = [None, AssertionError, None]
        link_import._parse(reader, 'x' * link_import.PARSE_PART * 3)
        self.assertEqual(reader.feed.call_count, 2)

    def test_time_of_a_download(self):
        with patch('local_listings.link_import.time.monotonic', return_value=100), patch('local_listings.link_import.make_client'), \
                patch('local_listings.link_import.body_chunks', return_value=[b'a', b'b']), patch('local_listings.link_import.open_checked') as opened:
            self.assertEqual(link_import._download('https://a.test', seconds=7, max_bytes=1)[0], b'ab')
        self.assertEqual(opened.call_args.kwargs['deadline'], 107)

    def test_letters_of_the_page(self):
        text = 'Їжак'
        for body, charset in ((text.encode('cp1251'), 'cp1251'), (b'<meta charset="cp1251">' + text.encode('cp1251'), ''), (text.encode(), ''), (text.encode(), 'zzz')):
            with self.subTest(charset=charset, body=body):
                self.assertTrue(link_import._decode(body, charset).endswith(text))
        for before, read in ((2048 - 23, True), (2048 - 10, False)):
            body = b' ' * before + b'<meta charset="cp1251">' + text.encode('cp1251')
            with self.subTest(before=before):
                self.assertIs(link_import._decode(body, '').endswith(text), read)

    def test_cars_for_search_engines(self):
        car, goods = {'@type': 'Car', 'n': 1}, {'@type': ['https://schema.org/Product'], 'n': 2}
        self.assertEqual(link_import._ld_cars(['zzz', json.dumps([goods]), json.dumps({'a': {'b': [car]}}), '"a\tb"']), [car, goods])
        self.assertEqual(link_import._ld_cars([json.dumps({'text': 'a'})[:-2] + '\t"}']), [])
        limit = link_import._NODES_MAX
        for before, found in ((limit - 1, 1), (limit, 0)):
            with self.subTest(before=before):
                self.assertEqual(len(link_import._ld_cars(['1'] * before + [json.dumps(car)])), found)

    def test_a_line_break_inside_the_description_is_read(self):
        self.assertEqual(len(link_import._ld_cars(['{"@type": "Car", "text": "a\nb"}'])), 1)

    def test_values_of_a_car(self):
        for value, said in (('x' * 400, 'x' * 300), ([], ''), (['a', 'b'], 'a'), ({'name': 'n', 'value': 'v'}, 'n'), ({'value': 5}, '5'), (True, ''), (None, ''), ({}, '')):
            with self.subTest(value=str(value)[:20]):
                self.assertEqual(link_import._said(value), said)
        limit = link_import._NUMBER_MAX
        for value, whole in (('0', ''), ('0.6', '1'), ('1', '1'), (limit - 1, str(limit - 1)), (limit, ''), ('-1', ''), ('x', '')):
            with self.subTest(value=value):
                self.assertEqual(link_import._whole(value), whole)

    def test_the_ad_of_a_car(self):
        base = {'name': 'N', 'brand': 'B', 'model': 'M'}
        for run, words in (({'value': 5, 'unitCode': 'SMI'}, 'пробіг 5 миль'), ({'value': 5, 'unitText': 'mi'}, 'пробіг 5 миль'), ({'value': 5, 'unitCode': 'KMT'}, 'пробіг 5 км'), ({'value': 5}, 'пробіг 5 км'), (5, 'пробіг 5 км')):
            with self.subTest(run=run):
                self.assertIn(words, link_import._ld_text({**base, 'mileageFromOdometer': run}).split('\n'))
        offers = [{'price': 7, 'priceCurrency': 'USD'}, {'price': 9, 'priceCurrency': 'EUR'}]
        for offer, line in ((offers, True), (offers[0], True), ([], False), ('x', False)):
            with self.subTest(offer=offer):
                self.assertIs('ціна 7 USD' in link_import._ld_text({**base, 'offers': offer}), line)
        self.assertEqual(link_import._ld_text({**base, 'modelDate': '2016-05-01'}), 'B M\n2016 рік\nN')
        self.assertEqual(link_import._ld_text({'name': 'N'}), 'N\nN')

    def test_pictures_of_a_car(self):
        self.assertEqual(link_import._ld_images({'image': [{'url': 'u', 'contentUrl': 'c'}, {'contentUrl': 'c'}, {'x': 1}, 'p', None]}), ['u', 'c', '', 'p'])
        self.assertEqual(link_import._ld_images({'image': 'p'}), ['p'])
        self.assertEqual(link_import._ld_images({}), [])

    def site(self, html):
        with patch('local_listings.link_import._page', return_value=(html, 'https://a.test/x/')):
            return link_import._site('https://a.test')

    def test_pictures_of_the_page_when_there_is_one_for_networks(self):
        inside = '<main><img src="g.jpg"></main>'
        for metas, photos in (([], ['g']), (['a'], ['a', 'g']), (['a', 'a'], ['a', 'a', 'g']), (['a', 'b'], ['a', 'b']), (['a', 'b', 'c'], ['a', 'b', 'c'])):
            head = ''.join(f'<meta property="og:image" content="{name}.jpg">' for name in metas)
            with self.subTest(metas=metas):
                self.assertEqual(self.site(head + inside).photos, [f'https://a.test/x/{name}.jpg' for name in photos])

    def test_heading(self):
        meta, title = '<meta property="og:title" content="O">', '<title>T</title>'
        for html, heading in ((f'<h1>H</h1>{meta}{title}', 'H'), (meta + title, 'O'), (title, 'T'), ('', '')):
            with self.subTest(html=html):
                self.assertEqual(self.site(html).texts[1], f'{heading}\n')


class FoundInPagesTests(CleanCacheTestCase):
    def read(self, *found, description=''):
        with patch('local_listings.link_import.ad_text.read', side_effect=[ad_text.Read(data) for data in found]):
            return link_import._read(link_import.Page(['x'] * len(found), description, []))[0]

    def test_less_reliable_texts_only_add(self):
        for first, second, result in (
            ({'make_id': 1}, {'make_id': 2, 'model_id': 5, 'vin': 'v', 'year': 3}, {'make_id': 1, 'year': 3}),
            ({'make_id': 2}, {'make_id': 1, 'model_id': 5, 'year': 3}, {'make_id': 2, 'year': 3}),
            ({'make_id': 1}, {'make_id': 1, 'model_id': 5, 'year': 3}, {'make_id': 1, 'model_id': 5, 'year': 3}),
            ({'make_id': 1}, {'model_id': 5}, {'make_id': 1, 'model_id': 5}),
            ({'price': '5'}, {'currency': 'USD', 'price': '6', 'year': 3}, {'price': '5', 'year': 3}),
            ({'price': '5'}, {'currency': 'USD', 'price': '5'}, {'price': '5', 'currency': 'USD'}),
            ({'year': 1}, {'description': 'd', 'color': 'red'}, {'year': 1, 'color': 'red'}),
        ):
            with self.subTest(first=first, second=second):
                self.assertEqual(self.read(first, second), result)

    def test_nothing_left_out_when_nothing_is_read(self):
        with patch('local_listings.link_import.ad_text.read', return_value=ad_text.Read({}, True)):
            self.assertEqual(link_import._read(link_import.Page(['x'], 'x', [])), ({}, False))

    def test_only_body_of_the_model(self):
        for body, data, result in (('suv', {}, 'suv'), ('', {}, None), ('suv', {'body_type': 'sedan'}, 'sedan')):
            with self.subTest(body=body, data=data), patch('local_listings.link_import.ad_form.only_body', return_value=body):
                self.assertEqual(link_import._complete(dict(data)).get('body_type'), result)

    def test_long_signed_links_are_left_out(self):
        limit = link_import.PHOTO_TOKEN_MAX
        for length, kept in ((limit, 1), (limit + 1, 0)):
            found = link_import.Page([''], '', ['https://a.test/p.jpg'])
            with self.subTest(length=length), patch('local_listings.link_import._from_link', return_value=found), patch('local_listings.link_import._read', return_value=({'year': 1}, False)), \
                    patch('local_listings.link_import._photo_token', return_value='x' * length):
                self.assertEqual(len(link_import.read_ad(make_user(), url='https://a.test')['photos']), kept)

    def test_downloads_at_the_same_time(self):
        for name, slots in (('user', link_import.SLOTS_OF_USER), ('site', link_import.SLOTS_OF_SITE)):
            with self.subTest(name=name):
                self.assertEqual(len({link_import._take_slot(name, slots) for _ in range(slots)}), slots)
                with self.assertRaises(link_import.Throttled):
                    link_import._take_slot(name, slots)


class FeedTests(CleanCacheTestCase):
    def test_a_run_that_is_still_alive(self):
        now = timezone.now()
        with patch('local_listings.dealer_feed.timezone.now', return_value=now):
            for age, running in ((dealer_feed.STALE_AFTER - timedelta(seconds=1), True), (dealer_feed.STALE_AFTER, False)):
                with self.subTest(age=age):
                    self.assertIs(dealer_feed.is_running(SimpleNamespace(running_since=now - age)), running)
        self.assertIs(dealer_feed.is_running(SimpleNamespace(running_since=None)), False)

    def answer(self, status, etag='', sent=''):
        answer = SimpleNamespace(status_code=status, headers={'etag': etag})
        opened = MagicMock()
        opened.return_value.__enter__.return_value = answer
        with patch('local_listings.dealer_feed.make_client'), patch('local_listings.dealer_feed.open_checked', opened), \
                patch('local_listings.dealer_feed.time.monotonic', return_value=100), patch('local_listings.dealer_feed.body_chunks', return_value=[b'x']) as body:
            self.sizes = body
            result = dealer_feed._fetch(SimpleNamespace(url='https://a.test', etag=sent))
        self.assertEqual(opened.call_args.kwargs['deadline'], 100 + dealer_feed.DOWNLOAD_SECONDS)
        return result

    @override_settings(DEALER_FEED_MAX_SIZE_MB=3)
    def test_answers_of_the_server(self):
        self.assertEqual(self.answer(200), (b'x', ''))
        self.assertEqual(self.sizes.call_args.kwargs['max_bytes'], 3 * 1024 * 1024)
        self.assertIsNone(self.answer(304, sent='e'))
        for status, sent in ((304, ''), (199, 'e'), (201, 'e'), (206, 'e'), (305, 'e'), (303, 'e'), (500, 'e')):
            with self.subTest(status=status, sent=sent), self.assertRaises(dealer_feed.FeedProblem):
                self.answer(status, sent=sent)

    def test_marks_of_a_file_that_are_kept(self):
        for etag, kept in (('x' * 199, True), ('x' * 200, True), ('x' * 201, False), ('ї', False), ('a\x01', False)):
            with self.subTest(etag=etag[:3], length=len(etag)):
                self.assertEqual(self.answer(200, etag)[1], etag if kept else '')

    def test_fields_that_change_together(self):
        first, second = next(tuple(pair) for pair in map(tuple, dealer_feed._PAIRS) if len(pair) == 2)
        old = {first: 1, second: 2, 'zzz': 3}
        for new, changed in ((old, {}), ({**old, first: 9}, {first: 9, second: 2}), ({first: 9}, {first: 9}), ({**old, 'zzz': 9}, {'zzz': 9})):
            with self.subTest(new=new):
                self.assertEqual(dealer_feed._changes(old, new), changed)

    @override_settings(DEALER_FEED_MAX_FAILURES=3)
    def test_pause_after_failures(self):
        for before, paused, now_paused, told, failures in ((1, False, False, 0, 2), (2, False, True, 1, 3), (3, False, True, 1, 4), (2, True, True, 0, 3), (1000, True, True, 0, 1000)):
            feed = SimpleNamespace(failures=before, paused=paused)
            with self.subTest(before=before, paused=paused), patch('local_listings.dealer_feed._tell') as tell:
                dealer_feed._count_failure(feed, None, DealerFeedRunStatus.FAILED, 'x')
                self.assertEqual((feed.failures, feed.paused, tell.call_count), (failures, now_paused, told))

    def test_problems_kept(self):
        update = dealer_feed._Update.__new__(dealer_feed._Update)
        update.counts, update.problems, update.unfinished = Counter(), [], False
        for number in range(dealer_feed.PROBLEMS_KEPT + 2):
            update._note(number, 't' * 200, [{'column': '', 'message': 'm' * 9999}])
        self.assertEqual((len(update.problems), update.counts['problems']), (dealer_feed.PROBLEMS_KEPT, dealer_feed.PROBLEMS_KEPT + 2))
        self.assertEqual((len(update.problems[0]['title']), len(update.problems[0]['errors'][0]['message'])), (120, dealer_feed._MESSAGE_MAX))

    def test_a_draft_waits_for_enough_photos(self):
        for photos, need, waits in ((0, 0, True), (1, 0, False), (1, 2, True), (2, 2, False), (3, 2, False)):
            update = dealer_feed._Update.__new__(dealer_feed._Update)
            update.counts, update.unfinished, update.submitting, update.feed = Counter(), False, False, SimpleNamespace(pk=1)
            ad = SimpleNamespace(status=dealer_feed.Status.DRAFT, images=SimpleNamespace(count=lambda photos=photos: photos))
            with self.subTest(photos=photos, need=need), patch('local_listings.dealer_feed.LocalListing.objects.get', return_value=ad), \
                    patch('local_listings.dealer_feed.DealerFeed.objects.filter'), patch('local_listings.dealer_feed.min_photos', return_value=need):
                update._submit(1)
                self.assertEqual((update.counts['waiting_photos'], update.unfinished), (int(waits), True))


class LeadTests(CleanCacheTestCase):
    def test_window_of_repeats(self):
        now = timezone.now()
        lead = make_lead(phone='+380501234567')
        for minutes, window, repeat in ((9, 10, True), (10, 10, False), (11, 10, False), (0, 0, False), (0, 1, True), (0, -1, False), (0, None, False)):
            Lead.objects.filter(pk=lead.pk).update(created_at=now - timedelta(minutes=minutes))
            with self.subTest(minutes=minutes, window=window), override_settings(LEAD_DUPLICATE_WINDOW_MINUTES=window):
                self.assertEqual(leads.find_phone_duplicate('+380501234567', now), lead if repeat else None)
        with override_settings(LEAD_DUPLICATE_WINDOW_MINUTES=10):
            self.assertIsNone(leads.find_phone_duplicate('', now))
            Lead.objects.filter(pk=lead.pk).update(created_at=now)
            self.assertEqual(leads.find_phone_duplicate('+380501234567'), lead)

    def test_long_notes(self):
        lead, by = make_lead(), make_broker()
        lead = leads.change_status(lead, 'in_progress', by=by, note='n' * 900)
        leads.set_partner_status(lead, 'v' * 20, by=by, is_admin=True)
        self.assertLessEqual({len(note) for note in LeadStatusChange.objects.filter(lead=lead).values_list('note', flat=True)}, {0, 500, len(f'partner: — → {"v" * 20}')})
        self.assertEqual(len(leads._journal_safe('ж' * 150)), 100)

    def test_a_request_of_another_broker(self):
        owner, other = make_broker(), make_broker()
        for number, action in enumerate((lambda lead: leads.broker_change_status(lead, 'in_progress', by=other), lambda lead: leads.set_partner_status(lead, 'x', by=other), lambda lead: leads.qualify_lead(lead, {}, by=other))):
            lead = make_lead(assigned_to=owner, public_id=f'T-{number}')
            with self.subTest(number=number), self.assertRaises(leads.AlreadyTaken):
                action(lead)

    def test_a_reminder_of_the_new_person(self):
        now = timezone.now()
        old, new = make_broker(), make_broker()
        with patch('leads.services.timezone.now', return_value=now):
            for after, notified, again in ((1, True, True), (0, True, False), (-1, True, False), (-1, False, True)):
                reminder = LeadReminder.objects.create(lead=make_lead(public_id=f'T-{after}-{notified}'), author=old, remind_at=now + timedelta(minutes=after), handled_at=now, notified_at=now if notified else None)
                with self.subTest(after=after, notified=notified):
                    leads._move_reminder(reminder.lead, new)
                    reminder.refresh_from_db()
                    self.assertEqual((reminder.author, reminder.handled_at is None, reminder.status), (new, again, ReminderStatus.OPEN))


class PictureTests(SimpleTestCase):
    def stored(self, image, fmt='PNG', **kw):
        out = io.BytesIO()
        image.save(out, format=fmt, **kw)
        out.seek(0)
        return out

    def test_the_smallest_picture(self):
        for size in ((1, 1), (1, 5), (5, 1), (2, 2)):
            with self.subTest(size=size):
                self.assertEqual(Image.open(uploads.sanitize_image(self.stored(Image.new('RGB', size)))).size, size)

    def test_moving_pictures(self):
        frames = [Image.new('RGB', (5, 5), color) for color in ('red', 'blue')]
        for kw, fmt in (({}, 'WEBP'), ({'save_all': True, 'append_images': frames[1:]}, 'WEBP')):
            with self.subTest(moving=bool(kw)):
                if kw:
                    with self.assertRaisesMessage(uploads.ImageUploadError, 'Анімовані'):
                        uploads.sanitize_image(self.stored(frames[0], fmt, **kw))
                else:
                    self.assertTrue(uploads.sanitize_image(self.stored(frames[0], fmt)))

    def test_colours_that_are_kept(self):
        for mode, saved in (('L', 'L'), ('RGB', 'RGB'), ('RGBA', 'RGBA'), ('P', 'RGB'), ('1', 'RGB'), ('LA', 'RGBA')):
            with self.subTest(mode=mode):
                self.assertEqual(Image.open(uploads.sanitize_image(self.stored(Image.new(mode, (5, 5))))).mode, saved)

    def test_size_in_bytes(self):
        for extra, read in ((-1, False), (0, True), (1, True)):
            file = io.BytesIO(b'x' * 10)
            file.read(3)
            with self.subTest(extra=extra):
                if read:
                    self.assertEqual(uploads._read_limited(file, 10 + extra), b'x' * 10)
                else:
                    with self.assertRaises(uploads.ImageUploadError):
                        uploads._read_limited(file, 10 + extra)

    def test_a_file_is_given_back_from_its_beginning(self):
        file = self.stored(Image.new('RGB', (50, 20)))
        file.seek(7)
        self.assertEqual(Image.open(uploads.make_thumbnail(file, max_side=10)).size, (10, 4))
        self.assertEqual(file.tell(), 0)


class RateTests(SimpleTestCase):
    """Two records that differ only by the time they were added: the later one is used, one without an id is the oldest."""

    def rows(self, **kw):
        return [SimpleNamespace(pk=pk, valid_from=DAY, valid_to=None, **kw) for pk in (2, 1, None)]

    def test_the_last_added_wins(self):
        brackets = self.rows(min_value_uah=Decimal(0), max_value_uah=None)
        for order in permutations(brackets):
            self.assertEqual(calculator.pick_pension_bracket(order, 5, DAY).pk, 2)
        for order in permutations(self.rows(from_currency='USD', to_currency='UAH', date=DAY)):
            self.assertEqual(calculator.pick_exchange_rate(order, 'USD', 'UAH', DAY).pk, 2)

    def test_order_on_the_page(self):
        catalog = calculator.RateCatalog(
            ua_delivery_rates=self.rows(sort_order=1, destination='x', eu_port='', quote_on_request=False, cost_usd=None), broker_service_fees=self.rows(sort_order=1, title='x'), repair_cost_ranges=self.rows(sort_order=1, damage_type='x'))
        shown = calculator.public_extra_options(catalog, DAY)
        orders = [[row['id'] for row in rows] for rows in shown.values() if isinstance(rows, list) and rows and 'id' in rows[0]]
        self.assertEqual(orders, [[None, 1, 2]] * len(orders))
        self.assertGreaterEqual(len(orders), 2)

    def test_excise_and_fees(self):
        rates = [SimpleNamespace(**vars(row), engine_cc_min=0, engine_cc_max=None) for row in self.rows(fuel_type='petrol')]
        params = {'auction': 'copart', 'member_type': 'a', 'payment_type': 'b', 'title_type': 'any', 'auction_price_usd': '5', 'auction_location': 'x', 'us_port': 'y', 'eu_port': 'z', 'fuel_type': 'petrol', 'engine_cc': 5}
        for order in permutations(range(3)):
            chosen = calculator.select_rates(calculator.RateCatalog(excise_rates=[rates[i] for i in order], broker_service_fees=[self.rows(sort_order=1)[i] for i in order]), params, DAY)
            with self.subTest(order=order):
                self.assertEqual((chosen.excise.pk, [fee.pk for fee in chosen.broker_fees]), (2, [None, 1, 2]))

    def test_age_of_a_car(self):
        for year, coefficient in ((2027, 1), (2026, 1), (2025, 1), (2024, 2), (2012, 14), (2011, 15), (2010, 15)):
            with self.subTest(year=year):
                self.assertEqual(calculator.calc_age_coeff(year, 2026), coefficient)

    def test_an_estimate_is_said_to_be_one(self):
        fields = calculator.LandedCostBreakdown.__dataclass_fields__
        self.assertEqual({name: fields[name].default for name in ('is_estimate', 'ua_delivery_pending', 'broker_services_pending')},
                         {'is_estimate': True, 'ua_delivery_pending': True, 'broker_services_pending': True})


class CollectionTests(CleanCacheTestCase):
    def check(self, total, listed, gone):
        rows = [SimpleNamespace(external_id=str(number), pk=number) for number in range(total)]
        adapter = SimpleNamespace(inventory=lambda: [SimpleNamespace(external_id=str(number)) for number in listed], seen_at=lambda: None, complete=True,
                                  check_alive=lambda keys: {key: lot_collect.Listing.Availability.REMOVED if int(key) in gone else 'x' for key in keys})
        with patch('integrations.lot_collect.Listing.objects.filter', return_value=rows), patch('integrations.lot_collect.LotSyncRun', side_effect=lambda **kw: SimpleNamespace(found=0, removed=0, sold=0, errors=0, message='')), \
                patch('integrations.lot_collect.mark_unavailable', return_value=True):
            return lot_collect._check(None, adapter).removed

    def test_an_answer_that_lost_most_of_the_lots(self):
        for total, gone in ((1, 1), (2, 1), (4, 2), (5, 2)):
            with self.subTest(total=total, gone=gone):
                self.assertEqual(self.check(total, range(gone, total), set(range(gone))), gone)
        for total, gone in ((2, 2), (3, 2), (4, 3), (5, 3)):
            with self.subTest(total=total, gone=gone), self.assertRaises(lot_collect.SourceUnavailable):
                self.check(total, range(gone, total), set(range(gone)))
        with self.assertRaises(lot_collect.SourceUnavailable):
            self.check(2, [], set())

    def test_new_file_of_the_register(self):
        old = SimpleNamespace(slice_date=DAY, rows_stored=1000)
        share, bad = mvs.MIN_ROWS_SHARE, mvs.MAX_BAD_SHARE
        for changes, force, good in (
            ({}, False, True), ({'slice_date': DAY - timedelta(days=1)}, True, False), ({'rows_bad': int(1000 * bad)}, False, True), ({'rows_bad': int(1000 * bad) + 1}, False, False),
            ({'rows_bad': 1000}, True, True), ({'rows_stored': int(1000 * share)}, False, True), ({'rows_stored': int(1000 * share) - 1}, False, False), ({'rows_stored': 1}, True, True),
        ):
            batch = SimpleNamespace(**{'slice_date': DAY, 'rows_read': 1000, 'rows_bad': 0, 'rows_stored': 1000, **changes})
            with self.subTest(changes=changes, force=force):
                if good:
                    mvs._check_against_active(batch, old, force)
                else:
                    with self.assertRaises(mvs.MvsImportError):
                        mvs._check_against_active(batch, old, force)

    def test_rows_are_saved_in_parts(self):
        fields = {'reg_date': DAY, 'operation': '1', 'make': 'm', 'model': 'm', 'make_year': 2000, 'engine_cc': 1, 'fuel': 'f'}
        for total, sizes in ((2, [2, 0]), (3, [3, 0]), (4, [3, 1]), (7, [3, 3, 1])):
            batch = SimpleNamespace(rows_read=0, rows_skipped=0, rows_bad=0)
            if total < 3:
                sizes = [total]
            with self.subTest(total=total), patch('integrations.mvs.BATCH_SIZE', 3), patch('integrations.mvs._csv_rows', return_value=[(None, None)] * total), \
                    patch('integrations.mvs.parse_row', return_value=('store', fields)), patch('integrations.mvs.MvsRegistration') as table:
                mvs.load_archive(batch, None)
                self.assertEqual([len(call.args[0]) for call in table.objects.bulk_create.call_args_list], sizes)

    def test_long_address_and_error(self):
        self.assertEqual(len(mvs._start(2026, 'u' * 900, '').resource_url), 500)
        MvsImport.objects.all().delete()
        with patch('integrations.mvs._download_archive', side_effect=ValueError('e' * 900)), self.assertRaises(ValueError), self.assertLogs('integrations.mvs', 'ERROR'):
            mvs.import_year(None, 2026, 'u', '')
        self.assertEqual(len(MvsImport.objects.get().error), 500)


class RankTests(SimpleTestCase):
    def test_a_short_word_is_a_whole_one(self):
        from local_listings import search
        for word, whole in (('3', True), ('35', False), ('mazda', False)):
            queryset = MagicMock()
            queryset.alias.return_value = queryset
            queryset.filter.return_value = queryset
            with self.subTest(word=word), patch('local_listings.search.connection', SimpleNamespace(vendor='postgresql')), patch('local_listings.search._alias_matches', return_value=[Q()]), \
                    patch('local_listings.search._description_match', return_value=Q()):
                search.apply_search(queryset, word)
                self.assertIs(any(str(value).endswith(' ') for _, value in leaves(queryset.filter.call_args.args[0]) if isinstance(value, str)), whole)

    def test_typos_are_searched_only_in_long_words(self):
        from local_listings import search
        limit = search.MIN_SIMILAR_LEN
        for word, similar, used in (('bnmklp'[:limit - 1], True, False), ('bnmklp'[:limit], True, True), ('bnmklp', False, False), ('123456', True, False)):
            queryset = MagicMock()
            queryset.alias.return_value = queryset
            queryset.filter.return_value = queryset
            with self.subTest(word=word, similar=similar), patch('local_listings.search.connection', SimpleNamespace(vendor='postgresql')), patch('local_listings.search._alias_matches', return_value=[Q()]):
                search.apply_search(queryset, word, similar=similar)
                self.assertIs(any('similarity_0' in call.kwargs for call in queryset.alias.call_args_list), used)


def leaves(q):
    for child in q.children:
        if isinstance(child, Q):
            yield from leaves(child)
        else:
            yield child
