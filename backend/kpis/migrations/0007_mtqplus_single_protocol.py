from django.db import migrations

from kpis.services.method_kpis import seed_kpis


def forwards(apps, schema_editor):
    # One protocol "MTQPlus" holds all 13 MTQ metrics (the five per-C protocols stay, inactive, for old sessions).
    # Idempotent; does nothing on an empty database (run `manage.py seed_method` after loading a dump).
    seed_kpis(apps)


class Migration(migrations.Migration):

    dependencies = [
        ("kpis", "0006_mtqplus_structure"),
        ("assessments", "0006_mtq_reports_import"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
