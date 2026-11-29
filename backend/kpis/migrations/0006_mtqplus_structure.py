from django.db import migrations

from kpis.services.method_kpis import seed_kpis


def forwards(apps, schema_editor):
    # MTQPlus: official factor names, a score per C, STEN 1-10, Personality Growth not scored.
    # Idempotent; does nothing on an empty database (run `manage.py seed_method` after loading a dump).
    seed_kpis(apps)


class Migration(migrations.Migration):

    dependencies = [
        ("kpis", "0005_method_review_data"),
        ("assessments", "0005_assessmentsession_program_session"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
