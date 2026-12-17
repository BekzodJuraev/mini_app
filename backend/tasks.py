import io
import logging
from threading import Thread

import telegram
from django.utils import timezone

import config
from . import max_bot
from .models import Check_Drugs, Notification_drugs, Profile
from .notification_text import reminder_text
from .profile_time import get_profile_timezone

logger = logging.getLogger(__name__)
bot = telegram.Bot(config.API_TOKEN)


def _profile_recipients(profile):
    return profile.telegram_id, profile.max_id if config.MAX_BOT else None


def _send_to_messengers(recipients, send_telegram, send_max):
    telegram_id, max_id = recipients
    for channel, recipient, sender in (('Telegram', telegram_id, send_telegram), ('MAX', max_id, send_max)):
        if not recipient:
            continue
        try:
            sender(recipient)
        except Exception as error:
            # Avoid logging bot tokens, recipient identifiers or health message contents.
            response = getattr(error, 'response', None)
            logger.warning('%s delivery failed (%s, status %s)', channel, type(error).__name__, getattr(response, 'status_code', None))


def send_user_notification(user_id, message_text=None, *, profile_id=None, reminder=None, **values):
    profiles = Profile.objects.filter(username__is_active=True)
    if profile_id is not None:
        profile = profiles.filter(pk=profile_id).first()
        if profile is None:
            return
        recipients = _profile_recipients(profile)
    elif user_id:
        # Pre-deployment jobs carry only the original Telegram recipient.
        profile = profiles.filter(telegram_id=user_id).only('notification_language').first()
        if profile is None:
            return
        recipients = user_id, None
    else:
        return

    if reminder:
        message_text = reminder_text(reminder, profile.notification_language, **values)
    _send_to_messengers(
        recipients,
        lambda recipient: bot.send_message(chat_id=recipient, text=message_text, parse_mode='Markdown'),
        lambda recipient: max_bot.send_message(recipient, message_text),
    )


def send_morning_food_reminder(user_id=None, *, profile_id=None):
    send_user_notification(user_id, profile_id=profile_id, reminder='food')


def send_calorie_limit_warning(user_id=None, *, profile_id=None):
    send_user_notification(user_id, profile_id=profile_id, reminder='calories')


def send_habit_confirmation(user_id=None, *, profile_id=None):
    send_user_notification(user_id, profile_id=profile_id, reminder='habit')


def send_habit_not_finished_warning(user_id=None, *, profile_id=None):
    send_user_notification(user_id, profile_id=profile_id, reminder='missed_habit')


def send_medication_reminder(user_id, category, name, day, time_day, method, *, profile_id=None, **kwargs):
    send_user_notification(
        user_id, profile_id=profile_id, reminder='medication',
        category=category, name=name, day=day, time_day=time_day, method=method,
    )


def send_missed_medication_warning(user_id=None, notif_id=None, **kwargs):
    notification = Notification_drugs.objects.select_related('drugs__profile').filter(pk=notif_id).first()
    if notification is None:
        return
    today = timezone.localdate(timezone=get_profile_timezone(notification.drugs.profile))
    taken = Check_Drugs.objects.filter(notification=notification, date=today, is_taken=True).exists()

    if not taken:
        send_user_notification(user_id, profile_id=notification.drugs.profile_id, reminder='missed_medication')


def send_health_reminder(user_id=None, *, profile_id=None):
    send_user_notification(user_id, profile_id=profile_id, reminder='pressure')


def send_female_health_reminder(user_id, title, description, *, profile_id=None, **kwargs):
    """Напоминание по женскому календарю (по макету)"""
    text = (
        f"🔔 *{title}*\n\n"
        f"💊 {description}"
    )
    send_user_notification(user_id, text, profile_id=profile_id)

def send_pdf_to_messengers_async(profile, pdf_bytes: bytes, filename: str, caption: str = "Ваш PDF-отчёт"):
    """Send a copy to the linked messengers independently of the PDF download."""
    recipients = _profile_recipients(profile)
    if not any(recipients) and profile.family_id:
        recipients = _profile_recipients(profile.family)
    if not any(recipients):
        return

    def send_telegram(recipient):
        with io.BytesIO(pdf_bytes) as document:
            document.name = filename
            bot.send_document(chat_id=recipient, document=document, filename=filename, caption=caption)

    def send_report():
        _send_to_messengers(recipients, send_telegram, lambda recipient: max_bot.send_pdf(recipient, pdf_bytes, filename, caption))

    try:
        Thread(target=send_report, daemon=True).start()
    except RuntimeError:
        logger.exception('Could not start messenger PDF delivery')
