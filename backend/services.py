import logging
import zoneinfo
from datetime import datetime, timedelta

from django.db.models import Q
from django_q.tasks import schedule
from django_q.models import Schedule

import config
from .models import Drugs, NotificationFemale, Profile
from .profile_time import get_profile_timezone


logger = logging.getLogger(__name__)


def schedule_all_morning_reminders():
    connected = Q(telegram_id__gt=0, timezone__isnull=False)
    if config.MAX_BOT:
        connected |= Q(max_id__isnull=False)
    profiles = Profile.objects.filter(connected, username__is_active=True)

    for profile in profiles:
        now_user = datetime.now(get_profile_timezone(profile))
        today = now_user.date()

        # Вспомогательная функция для расчета времени отправки
        def get_utc_run_time(hour, minute):
            target_time = now_user.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if target_time < now_user:
                target_time += timedelta(days=1)
            return target_time.astimezone(zoneinfo.ZoneInfo("UTC"))

        reminders = (
            ('habit_remind', 'send_habit_confirmation', profile.notification_habit, 12, 5),
            ('habit_check', 'send_habit_not_finished_warning', profile.notification_habit, 20, 0),
            ('calories_morning', 'send_morning_food_reminder', profile.notification_calories, 8, 0),
            ('health_morning', 'send_health_reminder', profile.notification_health, 8, 0),
        )
        for prefix, function, enabled, hour, minute in reminders:
            name = f'{prefix}_profile_{profile.pk}'
            func = f'backend.tasks.{function}'
            Schedule.objects.filter(func=func, name__in=(name, f'{prefix}_{profile.telegram_id}')).delete()
            if enabled:
                schedule(func, profile_id=profile.pk, name=name, schedule_type=Schedule.ONCE,
                         next_run=get_utc_run_time(hour, minute))

        # --- БЛОК: ЖЕНСКИЙ КАЛЕНДАРЬ ---
        # Сначала очищаем старые задачи на сегодня для этого пользователя
        female_notifs = NotificationFemale.objects.filter(profile=profile)
        for f_notif in female_notifs:
            Schedule.objects.filter(name=f"female_notif_{f_notif.id}_{today}").delete()

        if getattr(profile, 'notification_female', False):
            for f_notif in female_notifs:
                # Если стоит галочка "за 3 дня", вычитаем 3 дня от указанной даты
                if f_notif.three_days_before:
                    target_date = f_notif.created_at - timedelta(days=3)
                else:
                    target_date = f_notif.created_at

                # Если день отправки — сегодня, планируем на 09:00 утра
                if target_date == today:
                    task_female = f"female_notif_{f_notif.id}_{today}"
                    schedule(
                        'backend.tasks.send_female_health_reminder',
                        None,
                        f_notif.title,
                        f_notif.description,
                        profile_id=profile.pk,
                        name=task_female,
                        schedule_type=Schedule.ONCE,
                        next_run=get_utc_run_time(8, 0)
                    )

        # --- БЛОК: ЛЕКАРСТВА ---
        user_drugs = Drugs.objects.filter(profile=profile)

        # Очищаем старые задачи по лекарствам
        for drug in user_drugs:
            for notif in drug.notifications_drugs.all():
                Schedule.objects.filter(name=f"drug_{notif.id}_{today}").delete()
                Schedule.objects.filter(name=f"check_drug_{notif.id}_{today}").delete()

        if not profile.notification_drugs:
            continue

        for drug in user_drugs:
            notifications = drug.notifications_drugs.all()
            cat = str(drug.catigories)
            d_name = str(drug.name)
            day = str(drug.day)
            time_day = str(drug.time_day)
            method = str(drug.intake)

            for notif in notifications:
                task_d = f"drug_{notif.id}_{today}"
                task_c = f"check_drug_{notif.id}_{today}"

                try:
                    h, m = map(int, notif.time.split(':'))
                    drug_utc_time = get_utc_run_time(h, m)

                    # А) Основное напоминание
                    schedule(
                        'backend.tasks.send_medication_reminder',
                        None,
                        cat,
                        d_name,
                        day,
                        time_day,
                        method,
                        profile_id=profile.pk,
                        name=task_d,
                        schedule_type=Schedule.ONCE,
                        next_run=drug_utc_time
                    )

                    # Б) Проверка пропуска (23:00)
                    schedule(
                        'backend.tasks.send_missed_medication_warning',
                        notif_id=notif.id,
                        name=task_c,
                        schedule_type=Schedule.ONCE,
                        next_run=get_utc_run_time(23, 0)
                    )
                except ValueError:
                    logger.warning('Invalid time for medication reminder %s', notif.id)


