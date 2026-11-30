from django.db import migrations

from assessments.services.mtq_merge import merge_split_sessions


def forwards(apps, schema_editor):
    # Merge the split MTQ sessions (Overall / Control / Commitment / Challenge / Confidence) of the same athlete and day
    # into one MTQPlus session. Values and change logs move; absorbed sessions stay, inactive, with a note.
    merge_split_sessions(apps)


class Migration(migrations.Migration):

    dependencies = [
        ("assessments", "0006_mtq_reports_import"),
        ("kpis", "0007_mtqplus_single_protocol"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
