import django.db.models.deletion
from django.db import migrations, models


def copy_links(apps, schema_editor):
    """Keep every existing link: ProgramSession.assessment_session (OneToOne) -> AssessmentSession.program_session."""
    ProgramSession = apps.get_model("programs", "ProgramSession")
    AssessmentSession = apps.get_model("assessments", "AssessmentSession")
    for ps in ProgramSession.objects.exclude(assessment_session__isnull=True):
        AssessmentSession.objects.filter(pk=ps.assessment_session_id).update(program_session=ps)


class Migration(migrations.Migration):

    dependencies = [
        ("assessments", "0004_metricchangelog"),
        ("programs", "0003_method_data"),
    ]

    operations = [
        migrations.AddField(
            model_name="assessmentsession",
            name="program_session",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="assessment_sessions", to="programs.programsession"),
        ),
        migrations.RunPython(copy_links, migrations.RunPython.noop),
    ]
