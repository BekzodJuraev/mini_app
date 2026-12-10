import logging
import re
from datetime import datetime, time, timedelta

from django.utils import timezone

from .models import Calories, CaloriesReportProfile, NutritionGoal, NutritionGoalHistory
from .profile_time import get_profile_timezone
from .prompt import get_nutrition_ai_analysis

logger = logging.getLogger(__name__)
VOLUME_PATTERN = re.compile(r'\d\s*(?:мл|л|литр\w*|миллилитр\w*|ml|l|lit[er]+s?)\b', re.IGNORECASE)


def calorie_goals_by_date(profile, dates):
    dates = sorted(dates)
    if not dates:
        return {}

    history = NutritionGoalHistory.objects.filter(profile=profile)
    goal = (history.filter(effective_date__lt=dates[0])
            .order_by('-effective_date').values_list('calories', flat=True).first())
    changes = iter(history.filter(effective_date__range=(dates[0], dates[-1]))
                   .order_by('effective_date').values_list('effective_date', 'calories'))
    change = next(changes, None)
    goals = {}
    for day in dates:
        while change is not None and change[0] <= day:
            goal = change[1]
            change = next(changes, None)
        goals[day] = goal
    return goals


def calorie_goal_percentage(kcal, goal):
    return round(100 * kcal / goal, 1) if goal else None


def calculate_monthly_nutrition_stats(profile, report_at=None):
    """
    Считает статистику питания за последние 30 дней только по подтвержденным записям (saved=True):
    - проценты выполнения нормы калорий по дням БЕЗ обрезки на 100%
    - среднюю частоту приёмов пищи в день (за дни, когда велись записи)
    - средние КБЖУ, клетчатку и воду за активные дни
    """
    report_at = report_at or timezone.now()
    profile_tz = get_profile_timezone(profile)
    today = timezone.localdate(report_at, profile_tz)
    start_date = today - timedelta(days=29)
    dates_list = [start_date + timedelta(days=i) for i in range(30)]

    records = Calories.objects.filter(
        profile=profile,
        created_at__gte=datetime.combine(start_date, time.min, tzinfo=profile_tz),
        created_at__lte=report_at,
        saved=True
    ).only('created_at', 'total', 'water_intake')

    goal = NutritionGoal.objects.filter(profile=profile).first()
    goal_calories = goal.calories if (goal and goal.calories and goal.calories > 0) else 0

    daily_totals = {}
    for r in records:
        d = timezone.localdate(r.created_at, profile_tz)
        if d not in daily_totals:
            daily_totals[d] = {
                'meals_count': 0,
                'kcal': 0.0,
                'protein': 0.0,
                'fat': 0.0,
                'carbs': 0.0,
                'fiber': 0.0,
                'water': 0.0,
            }

        daily_totals[d]['meals_count'] += 1

        if isinstance(r.total, dict):
            daily_totals[d]['kcal'] += float(r.total.get('ккал', 0) or 0)
            daily_totals[d]['protein'] += float(r.total.get('белок', 0) or 0)
            daily_totals[d]['fat'] += float(r.total.get('жир', 0) or 0)
            daily_totals[d]['carbs'] += float(r.total.get('углеводы', 0) or 0)
            daily_totals[d]['fiber'] += float(r.total.get('клетчатка', 0) or 0)

        daily_totals[d]['water'] += float(r.water_intake or 0)

    active_days_count = len(daily_totals)
    if not active_days_count:
        return None
    avg_meals = round(sum(x['meals_count'] for x in daily_totals.values()) / active_days_count, 1)
    avg_kcal = round(sum(x['kcal'] for x in daily_totals.values()) / active_days_count)
    avg_protein = round(sum(x['protein'] for x in daily_totals.values()) / active_days_count)
    avg_fat = round(sum(x['fat'] for x in daily_totals.values()) / active_days_count)
    avg_carbs = round(sum(x['carbs'] for x in daily_totals.values()) / active_days_count)
    avg_fiber = round(sum(x['fiber'] for x in daily_totals.values()) / active_days_count)
    avg_water = round(sum(x['water'] for x in daily_totals.values()) / active_days_count, 2)

    goals = calorie_goals_by_date(profile, dates_list)
    daily_calories = {day: totals['kcal'] for day, totals in daily_totals.items()}
    percentages_list = [calorie_goal_percentage(daily_calories.get(day, 0), goals[day]) for day in dates_list]

    return {
        "dates_list": dates_list,
        "percentages_list": percentages_list,
        "daily_calories": daily_calories,
        "has_goal": goal_calories > 0,
        "goal": (
            {
                "calories": goal.calories,
                "proteins": goal.proteins,
                "fats": goal.fats,
                "carbs": goal.carbs,
                "fiber": goal.fiber,
            }
            if goal_calories > 0
            else None
        ),
        "averages": {
            "meals_per_day": avg_meals,
            "calories": avg_kcal,
            "water_liters": avg_water,
            "carbs": avg_carbs,
            "proteins": avg_protein,
            "fiber": avg_fiber,
            "fats": avg_fat,
            "active_days": active_days_count,
        }
    }


def update_nutrition_ai_report_for_profile(profile, stats):
    # The PDF adds the measured water volume directly from the same stats used in its table.
    payload_for_ai = {
        "has_goal": stats["has_goal"],
        "user_goal": stats["goal"],
        "monthly_averages": {key: value for key, value in stats['averages'].items() if key != 'water_liters'},
        "instruction": (
            "Цель по калориям НЕ задана. СТРОГО ЗАПРЕЩЕНО сравнивать питание с какой-либо целью или упоминать прежние цели."
            if not stats["has_goal"]
            else f"Актуальная цель по калориям: {stats['goal']['calories']} ккал. Используй строго эти актуальные цифры."
        ),
    }

    try:
        ai_res = get_nutrition_ai_analysis(payload_for_ai)
        defaults = {}
        for field in ('diet_report', 'general_recommendations'):
            value = ai_res.get(field) or ''
            defaults[field] = value if isinstance(value, str) and not VOLUME_PATTERN.search(value) else ''

        report, _ = CaloriesReportProfile.objects.update_or_create(
            profile=profile,
            defaults=defaults,
        )
        return report
    except Exception:
        logger.exception('Failed to generate nutrition report for profile %s', profile.pk)
        return None
