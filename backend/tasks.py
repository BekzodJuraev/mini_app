from django.conf import settings
import telegram
from config import API_TOKEN
from .models import Check_Drugs, Notification_drugs
from django.utils import timezone
from .profile_time import get_profile_timezone
import logging
from threading import Thread

logger = logging.getLogger(__name__)
# Инициализация бота
bot = telegram.Bot(API_TOKEN)

# --- Вспомогательная функция (твой стиль) ---

def send_user_notification(user_id, message_text):
    """Базовая функция отправки сообщения"""
    bot.send_message(chat_id=user_id, text=message_text, parse_mode='Markdown')

# --- КАТЕГОРИЯ: ПИТАНИЕ ---

def send_morning_food_reminder(user_id):
    text = (
        "📸 *Сегодня нет записей о питании*\n\n"
        "Добавьте фото еды, чтобы корректно рассчитать дневную норму."
    )
    send_user_notification(user_id, text)

def send_calorie_limit_warning(user_id):
    text = (
        "⚠️ *Превышение дневной нормы калорий*\n\n"
        "Сегодня вы превысили рекомендуемую норму."
    )
    send_user_notification(user_id, text)


# --- КАТЕГОРИЯ: ПРИВЫЧКИ ---

def send_habit_confirmation(user_id):
    text = (
        "🔔 *Подтвердите выполнение привычки*\n\n"
        "Отметьте привычку как выполненную."
    )
    send_user_notification(user_id, text)

def send_habit_not_finished_warning(user_id):
    text = (
        "⚠️ *Привычка не выполнена*\n\n"
        "Сегодня привычка не была отмечена."
    )
    send_user_notification(user_id, text)


# --- КАТЕГОРИЯ: ЛЕКАРСТВА ---

def send_medication_reminder(user_id, category, name, day,time_day, method,**kwargs):
    text = (
        f"💊 *Напоминание о приёме лекарства:*\n\n"
        f"*Категория:* {category}\n"
        f"*Название:* {name}\n"
        f"*Курс:* {day} дней,{time_day} раза в день\n"
        f"*Способ приёма:* {method}"
    )
    send_user_notification(user_id, text)

def send_missed_medication_warning(user_id, notif_id, **kwargs):
    notification = Notification_drugs.objects.select_related('drugs__profile').filter(pk=notif_id).first()
    if notification is None:
        return
    today = timezone.localdate(timezone=get_profile_timezone(notification.drugs.profile))
    taken = Check_Drugs.objects.filter(notification=notification, date=today, is_taken=True).exists()

    if not taken:
        text = (
            f"⚠️ *Вы пропустили приём лекарства*\n\n"
            f"Сегодня лекарство  не было отмечено как принято."
        )
        send_user_notification(user_id, text)
def send_health_reminder(user_id):
    """Напоминание об измерении давления по макету"""
    text = (
        "🩺 *Пора измерить давление*\n"
        "Сделайте замер давления и\n"
        "внести данные в приложение.\n\n"

    )
    send_user_notification(user_id, text)

def send_female_health_reminder(user_id, title, description, **kwargs):
    """Напоминание по женскому календарю (по макету)"""
    text = (
        f"🔔 *{title}*\n\n"
        f"💊 {description}"
    )
    send_user_notification(user_id, text)

import io
def send_pdf_to_telegram_async(profile, pdf_bytes: bytes, filename: str, caption: str = "Ваш PDF-отчёт"):
    """Send a copy to Telegram independently of the PDF download."""

    tg_id = getattr(profile, 'telegram_id', None)
    if not tg_id and getattr(profile, 'family', None):
        tg_id = getattr(profile.family, 'telegram_id', None)

    if not tg_id:
        return

    def send_report():
        try:
            with io.BytesIO(pdf_bytes) as document:
                document.name = filename
                bot.send_document(chat_id=tg_id, document=document, filename=filename, caption=caption)
        except Exception:
            logger.exception('Failed to send PDF report to Telegram')

    try:
        Thread(target=send_report, daemon=True).start()
    except RuntimeError:
        logger.exception('Could not start Telegram PDF delivery')
