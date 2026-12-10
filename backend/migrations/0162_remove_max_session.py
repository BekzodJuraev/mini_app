from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('backend', '0161_consultation_payment')]

    operations = [migrations.DeleteModel(name='MaxSession')]
