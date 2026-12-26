"""Moderation in the bot and the hint about a body (frozen copy, the live defaults are in text_registry.REGISTRY)."""

from django.db import migrations

TEXTS = {
    'ad_body_unusual': '🤔 За реєстром МВС <b>{car}</b> майже не буває з кузовом «{body}». Перевірте, будь ласка.',
    'btn_ad_body_change': 'Обрати інший кузов',
    'btn_ad_body_sure': 'Так, саме {body}',
    'btn_menu_moderation': '🛡 Перевірка оголошень',
    'md_closed': 'Перевіряти оголошення можуть лише модератори.',
    'md_empty': '✅ Усі оголошення перевірено.',
    'md_card': '🛡 На перевірці: {count}\n\n<b>{title}</b>\n💵 {price} {currency}',
    'md_warn_contacts': '⚠️ У тексті є контакти: {kinds}.',
    'md_warn_phone': '⚠️ Телефон {phone} не збігається з підтвердженим. Повний номер в адмінці.',
    'md_hint': '⚠️ {text}',
    'md_hidden': 'вказано, на сайті приховано',
    'md_send_failed': '⚠️ Telegram не прийняв фото або опис. Перевірте оголошення в адмінці.',
    'md_warn_photos': '⚠️ Не вдалося показати фото: {count}. Перевірте їх в адмінці.',
    'md_gone': 'Це оголошення вже не на перевірці.',
    'md_changed': '⚠️ Продавець змінив оголошення, поки ви дивилися. Перевірте ще раз.',
    'md_approved': '✅ «{title}» опубліковано на сайті. У канал не надсилається: автопост вимкнено в адмінці або не дозволяють правила каналу.',
    'md_approved_channel': '✅ «{title}» опубліковано на сайті та надсилається в канал.',
    'md_ask_reason': 'Чому відхилити «{title}»? Причину побачить продавець.',
    'md_rejected': '❌ «{title}» відхилено.\nПричина: {reason}',
    'btn_md_approve': '✅ Опублікувати',
    'btn_md_reject': '❌ Відхилити',
    'btn_md_admin': 'Відкрити в адмінці',
    'btn_md_next': 'Пропустити',
    'btn_md_more': 'Наступне оголошення',
    'btn_md_reason_rules': 'Не відповідає правилам',
    'btn_md_back': 'Назад',
}


def fill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.get_or_create(key=key, defaults={'text': text})


def unfill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.filter(key=key, text=text).delete()


class Migration(migrations.Migration):
    dependencies = [('telegram_bot', '0024_search_alert_texts')]

    operations = [migrations.RunPython(fill, unfill)]
