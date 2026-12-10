from django.db import migrations, models


def move_max_ids(apps, schema_editor):
    profiles = apps.get_model('backend', 'Profile').objects.using(schema_editor.connection.alias)
    identities = apps.get_model('backend', 'MaxIdentity').objects.using(schema_editor.connection.alias)
    for user_id, max_id in identities.values_list('user_id', 'max_id').iterator():
        profile, created = profiles.get_or_create(username_id=user_id, defaults={'max_id': max_id})
        if not created:
            profile.max_id = max_id
            profile.save(update_fields=['max_id'])


def restore_max_ids(apps, schema_editor):
    profiles = apps.get_model('backend', 'Profile').objects.using(schema_editor.connection.alias)
    identities = apps.get_model('backend', 'MaxIdentity').objects.using(schema_editor.connection.alias)
    for user_id, max_id in profiles.filter(max_id__isnull=False).values_list('username_id', 'max_id').iterator():
        identities.create(user_id=user_id, max_id=max_id)


class Migration(migrations.Migration):
    dependencies = [('backend', '0162_remove_max_session')]

    operations = [
        migrations.AddField(
            model_name='profile',
            name='max_id',
            field=models.PositiveBigIntegerField(blank=True, null=True, unique=True),
        ),
        migrations.RunPython(move_max_ids, restore_max_ids),
        migrations.DeleteModel(name='MaxIdentity'),
    ]
