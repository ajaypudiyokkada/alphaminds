from django.db import migrations

from programs.services.method_programs import seed_programs


def forwards(apps, schema_editor):
    Program = apps.get_model("programs", "Program")
    ProgramCycle = apps.get_model("programs", "ProgramCycle")
    ProgramSession = apps.get_model("programs", "ProgramSession")

    # Any visit created before cycles existed gets a cycle 1 (in_training) so nothing is orphaned.
    for program in Program.objects.filter(sessions__cycle__isnull=True).distinct():
        cycle, _ = ProgramCycle.objects.get_or_create(
            program=program, cycle_number=1,
            defaults={"stage": "in_training", "start_date": program.start_date},
        )
        ProgramSession.objects.filter(program=program, cycle__isnull=True).update(cycle=cycle, phase="develop")

    # Elite template + baseline requirements; old MTQ-era templates are switched off. No-op on an empty DB.
    seed_programs(apps)


class Migration(migrations.Migration):

    dependencies = [
        ("programs", "0002_method_schema"),
        ("kpis", "0004_method_data"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
