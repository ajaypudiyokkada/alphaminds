from django.db import migrations

from programs.services.method_programs import seed_programs


def forwards(apps, schema_editor):
    # D-019: Elite personality = MTQ only, new requirements shape, draft Basic / Intermediate templates.
    # Idempotent; no-op on an empty database (run `manage.py seed_method` after loading a dump).
    seed_programs(apps)


class Migration(migrations.Migration):

    dependencies = [
        ("programs", "0005_interpretation_review"),
        ("kpis", "0006_mtqplus_structure"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
