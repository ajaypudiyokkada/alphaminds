from django.db import migrations

from programs.services.method_programs import seed_programs


def forwards(apps, schema_editor):
    # The Elite template's personality requirement is now the single MTQPlus protocol (an edited template is left alone).
    seed_programs(apps)


class Migration(migrations.Migration):

    dependencies = [
        ("programs", "0010_mtq_reports_import"),
        ("kpis", "0007_mtqplus_single_protocol"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
