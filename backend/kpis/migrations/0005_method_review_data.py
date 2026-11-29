from django.db import migrations

from kpis.services.method_kpis import seed_kpis


def forwards(apps, schema_editor):
    # Review decisions: Mental HIIT is training, text-typed numeric metrics become numbers (only when every
    # stored value parses), directions for the activity metrics, Social Connectedness scored from coach ratings.
    # Idempotent; does nothing on an empty database (run `manage.py seed_method` after loading a dump).
    seed_kpis(apps)


class Migration(migrations.Migration):

    dependencies = [
        ("kpis", "0004_method_data"),
        ("assessments", "0004_metricchangelog"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
