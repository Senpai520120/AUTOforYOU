"""11.10: `/searches` - pause, resume and delete the saved searches of the linked account. No network."""
from datetime import timedelta

from aiogram.types import BotCommand
from django.core.cache import cache
from django.utils import timezone

from saved_searches.models import SavedSearch
from tests.factories import make_user

from .tests_prigon import TG, PrigonCase

OTHER_TG = TG + 1


class SearchesBotTests(PrigonCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user(telegram_id=TG)
        cls.stranger = make_user(telegram_id=OTHER_TG)

    def setUp(self):
        super().setUp()
        cache.clear()
        self.mine = SavedSearch.objects.create(user=self.user, name='<BMW>', filters={})
        self.theirs = SavedSearch.objects.create(user=self.stranger, name='Чужий', filters={})

    def buttons(self):
        return [button for message in self.sent if getattr(message, 'reply_markup', None)
                for row in message.reply_markup.inline_keyboard for button in row]

    def press(self, action, search=None, **kw):
        return self.push(press=f'ss:{action}:{search.pk if search else 0}', **kw)

    def test_list_shows_only_own_searches(self):
        self.say('/searches')
        self.assertEqual([b.callback_data for b in self.buttons()], [f'ss:open:{self.mine.pk}', 'mn:home'])

    def test_name_is_escaped_in_the_card(self):
        self.assertIn('&lt;BMW&gt;', self.press('open', self.mine))

    def test_pause_and_resume_start_from_now(self):
        self.press('pause', self.mine)
        self.mine.refresh_from_db()
        self.assertFalse(self.mine.notify)
        self.assertEqual([b.callback_data for b in self.buttons()][0], f'ss:resume:{self.mine.pk}')
        before = timezone.now() - timedelta(seconds=1)
        self.press('resume', self.mine)
        self.mine.refresh_from_db()
        self.assertTrue(self.mine.notify)
        self.assertGreater(self.mine.notify_since, before)

    def test_delete_asks_first(self):
        self.press('delete', self.mine)
        self.assertTrue(SavedSearch.objects.filter(pk=self.mine.pk).exists())
        self.assertEqual([b.callback_data for b in self.buttons()],
                         [f'ss:delete_yes:{self.mine.pk}', f'ss:open:{self.mine.pk}'])
        self.press('delete_yes', self.mine)
        self.assertFalse(SavedSearch.objects.filter(pk=self.mine.pk).exists())

    def test_foreign_search_is_not_touched(self):
        for action in ('open', 'pause', 'resume', 'delete', 'delete_yes'):
            with self.subTest(action):
                reply = self.press(action, self.theirs)
                self.assertIn('Пошук не знайдено', reply)
                self.assertNotIn('Чужий', reply)
        self.theirs.refresh_from_db()
        self.assertTrue(self.theirs.notify)

    def test_unlinked_chat_changes_nothing(self):
        self.user.telegram_id = None
        self.user.save(update_fields=['telegram_id'])
        self.assertIn('прив\'яжіть Telegram', self.press('delete_yes', self.mine))
        self.assertTrue(SavedSearch.objects.filter(pk=self.mine.pk).exists())

    def test_banned_account_changes_nothing(self):
        self.user.is_banned = True
        self.user.save(update_fields=['is_banned'])
        self.press('pause', self.mine)
        self.mine.refresh_from_db()
        self.assertTrue(self.mine.notify)

    def test_group_chat_is_ignored(self):
        self.say('/searches', chat_type='group')
        self.press('delete_yes', self.mine, chat_type='group')
        self.assertEqual(self.sent, [])
        self.assertTrue(SavedSearch.objects.filter(pk=self.mine.pk).exists())

    def test_closed_catalogs(self):
        with self.settings(C2C_ENABLED=False, LOTS_ENABLED=False):
            self.press('delete_yes', self.mine)
        self.assertTrue(SavedSearch.objects.filter(pk=self.mine.pk).exists())

    def test_command_is_in_the_menu_while_a_catalog_is_open(self):
        from unittest.mock import patch

        from aiogram import Bot
        from asgiref.sync import async_to_sync

        from .bot_commands import install_bot_commands
        from .tests import BOT_TOKEN, mute_bot_profile

        mute_bot_profile(self)
        with patch.object(Bot, 'set_my_commands') as setter:
            async_to_sync(install_bot_commands)(Bot(token=BOT_TOKEN))
        self.assertIn(BotCommand(command='searches', description='Збережені пошуки'), setter.await_args.args[0])
