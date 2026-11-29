from django.db import migrations


def forwards(apps, schema_editor):
    # The "Mentor" role: group with no Django permissions on purpose (mentors have no admin access and cannot edit KPI config).
    Group = apps.get_model("auth", "Group")
    Group.objects.get_or_create(name="Mentor")


class Migration(migrations.Migration):

    dependencies = [
        ("athletes", "0005_mtq_reports_import"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
