from collections import defaultdict
from datetime import timedelta

from django.utils import timezone
from django.utils.dateparse import parse_time

from .models import Check_Drugs, Drugs
from .profile_time import get_profile_timezone


def calculate_monthly_medication_stats(profile, report_at):
    local_now = timezone.localtime(report_at, get_profile_timezone(profile))
    today = local_now.date()
    dates = [today - timedelta(days=offset) for offset in range(29, -1, -1)]

    courses = list(Drugs.objects.filter(profile=profile).prefetch_related('notifications_drugs'))
    if not courses:
        return None

    taken = set(Check_Drugs.objects.filter(
        notification__drugs__profile=profile, date__range=(dates[0], today), is_taken=True,
    ).values_list('notification_id', 'date'))
    planned_by_date = defaultdict(int)
    taken_by_date = defaultdict(int)

    for course in courses:
        end_date = course.created_at + timedelta(days=max(course.day, 1))
        schedule = []
        for notification in course.notifications_drugs.all():
            try:
                scheduled_time = parse_time(notification.time.strip())
            except ValueError:
                scheduled_time = None
            schedule.append((notification.pk, scheduled_time))

        for day in dates:
            if not course.created_at <= day < end_date:
                continue
            if not schedule and day < today:
                planned_by_date[day] += max(course.time_day, 1)
            for notification_id, scheduled_time in schedule:
                if day == today and (scheduled_time is None or scheduled_time > local_now.time()):
                    continue
                planned_by_date[day] += 1
                taken_by_date[day] += (notification_id, day) in taken

    return {
        'dates_list': dates,
        'percentages_list': [
            round(100 * taken_by_date[day] / planned_by_date[day], 1) if planned_by_date[day] else 0.0
            for day in dates
        ],
        'total_planned': sum(planned_by_date.values()),
        'total_taken': sum(taken_by_date.values()),
        'missed_days_count': sum(taken_by_date[day] < planned_by_date[day] for day in dates),
    }
