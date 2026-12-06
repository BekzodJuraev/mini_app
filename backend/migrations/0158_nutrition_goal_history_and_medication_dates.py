from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import django.db.models.deletion
from django.db import migrations, models
from django.utils import timezone


def seed_nutrition_goal_history(apps, schema_editor):
    goal_model = apps.get_model('backend', 'NutritionGoal')
    history_model = apps.get_model('backend', 'NutritionGoalHistory')
    using = schema_editor.connection.alias
    goals = goal_model.objects.using(using).select_related('profile')

    for goal in goals.iterator():
        profile_tz = timezone.get_default_timezone()
        if goal.profile.timezone:
            try:
                profile_tz = ZoneInfo(goal.profile.timezone)
            except (ValueError, ZoneInfoNotFoundError):
                pass
        history_model.objects.using(using).create(
            profile_id=goal.profile_id,
            effective_date=timezone.localdate(goal.updated_at, profile_tz),
            calories=goal.calories,
        )


class Migration(migrations.Migration):
    dependencies = [('backend', '0157_childcalendarevent_description_en_and_more')]

    operations = [
        migrations.AlterField(
            model_name='drugs', name='created_at',
            field=models.DateField(default=timezone.localdate, editable=False),
        ),
        migrations.AlterField(
            model_name='check_drugs', name='date',
            field=models.DateField(default=timezone.localdate, editable=False),
        ),
        migrations.CreateModel(
            name='NutritionGoalHistory',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('effective_date', models.DateField()),
                ('calories', models.PositiveIntegerField()),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='backend.profile')),
            ],
            options={
                'constraints': [
                    models.UniqueConstraint(fields=('profile', 'effective_date'), name='unique_nutrition_goal_date'),
                ],
            },
        ),
        migrations.RunPython(seed_nutrition_goal_history, migrations.RunPython.noop),
    ]
