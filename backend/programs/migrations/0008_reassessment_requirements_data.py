from django.db import migrations

from programs.services.method_programs import seed_programs


def forwards(apps, schema_editor):
    # Re-assessment requirements: Elite = baseline list with Personality Growth optional. Idempotent.
    seed_programs(apps)


class Migration(migrations.Migration):

    dependencies = [("programs", "0007_reassessment_requirements")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
