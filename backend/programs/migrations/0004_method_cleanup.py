import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Method foundation, part 3: drop the MTQ-driven fields and the old per-program session numbering."""

    dependencies = [
        ("assessments", "0005_assessmentsession_program_session"),
        ("programs", "0003_method_data"),
    ]

    operations = [
        migrations.RemoveIndex(model_name="programsession", name="progsess_prog_date_idx"),
        migrations.RemoveConstraint(model_name="programsession", name="progsess_unique_number"),
        migrations.AlterModelOptions(name="programsession", options={"ordering": ["cycle", "session_number"]}),
        migrations.RemoveField(model_name="programsession", name="program"),
        migrations.RemoveField(model_name="programsession", name="assessment_session"),
        migrations.AlterField(
            model_name="programsession",
            name="cycle",
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="sessions", to="programs.programcycle"),
        ),
        migrations.AddIndex(
            model_name="programsession",
            index=models.Index(fields=["cycle", "scheduled_date"], name="progsess_cycle_date_idx"),
        ),
        migrations.AddConstraint(
            model_name="programsession",
            constraint=models.UniqueConstraint(fields=("cycle", "session_number"), name="progsess_unique_number"),
        ),
        migrations.RemoveField(model_name="program", name="mtq_session"),
        migrations.RemoveField(model_name="program", name="mtq_total_score"),
        migrations.RemoveField(model_name="program", name="program_type"),
    ]
