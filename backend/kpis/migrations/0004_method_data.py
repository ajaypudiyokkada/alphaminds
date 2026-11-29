from django.db import migrations

from kpis.services.method_kpis import seed_kpis


def forwards(apps, schema_editor):
    # Renames the pillars, creates Social Connectedness, classifies metrics, adds Application metrics.
    # Does nothing on an empty database; run `manage.py seed_method` after loading a data dump.
    seed_kpis(apps)


class Migration(migrations.Migration):

    dependencies = [
        ("kpis", "0003_method_fields"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
