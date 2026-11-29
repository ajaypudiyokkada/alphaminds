import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Method foundation, part 1: add everything new, change nothing that existing code still needs."""

    dependencies = [
        ("athletes", "0001_initial"),
        ("kpis", "0004_method_data"),
        ("programs", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # The old OneToOne's reverse name would clash with AssessmentSession.program_session (added next).
        migrations.AlterField(
            model_name="programsession",
            name="assessment_session",
            field=models.OneToOneField(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="legacy_program_session", to="assessments.assessmentsession",
                help_text="Linked assessment session with KPI data",
            ),
        ),
        migrations.AddField(
            model_name="programtemplate",
            name="tier",
            field=models.CharField(
                choices=[("basic", "Basic"), ("intermediate", "Intermediate"), ("elite", "Elite Athlete")],
                db_index=True, default="basic", max_length=20,
            ),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="programtemplate",
            name="baseline_requirements",
            field=models.JSONField(blank=True, default=dict, help_text="{pillar_slug: [protocol codes]}: the baseline is complete when every one has a completed assessment, however many visits that takes."),
        ),
        migrations.AddField(
            model_name="programtemplate",
            name="default_cycle_plan",
            field=models.JSONField(blank=True, default=dict, help_text="Suggested weeks / sessions per cycle. A starting point only; the coach adjusts it."),
        ),
        migrations.AlterField(
            model_name="programtemplate",
            name="program_type",
            field=models.CharField(blank=True, help_text="Plain duration label for display, e.g. '12-week cycles'. The tier is the identifier.", max_length=50),
        ),
        migrations.AlterField(
            model_name="programtemplate",
            name="duration_weeks",
            field=models.PositiveIntegerField(help_text="Weeks in one cycle"),
        ),
        migrations.AlterField(
            model_name="programtemplate",
            name="protocols",
            field=models.ManyToManyField(blank=True, help_text="Every protocol this template can use (the baseline-required ones for Elite).", related_name="program_templates", to="kpis.kpiprotocol"),
        ),
        migrations.AlterModelOptions(
            name="programtemplate",
            options={"ordering": ["tier", "name"]},
        ),
        migrations.AddConstraint(
            model_name="programtemplate",
            constraint=models.UniqueConstraint(fields=("tier", "name"), name="program_template_tier_name_uq"),
        ),
        migrations.CreateModel(
            name="ProgramCycle",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("cycle_number", models.PositiveIntegerField()),
                ("stage", models.CharField(choices=[("assessing", "1. Assess"), ("goal_setting", "2. Goal setting"), ("planning", "3. Program"), ("in_training", "4. Calendar (in training)"), ("reassessing", "5. Re-assess"), ("completed", "Completed")], db_index=True, default="assessing", help_text="Changed only through programs.services.cycles, which enforces the stage rules.", max_length=20)),
                ("start_date", models.DateField()),
                ("end_date", models.DateField(blank=True, null=True)),
                ("plan_notes", models.TextField(blank=True)),
                ("baseline_source", models.ForeignKey(blank=True, help_text="Previous cycle whose re-assessment is this cycle's baseline (empty for cycle 1).", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="next_cycles", to="programs.programcycle")),
                ("focus_pillars", models.ManyToManyField(blank=True, related_name="focus_cycles", to="kpis.kpidomain")),
                ("program", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="cycles", to="programs.program")),
            ],
            options={"db_table": "program_cycle", "ordering": ["program", "cycle_number"]},
        ),
        migrations.AddConstraint(
            model_name="programcycle",
            constraint=models.UniqueConstraint(fields=("program", "cycle_number"), name="program_cycle_number_uq"),
        ),
        migrations.AddField(
            model_name="programsession",
            name="cycle",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="sessions", to="programs.programcycle"),
        ),
        migrations.AddField(
            model_name="programsession",
            name="phase",
            field=models.CharField(choices=[("assess", "Assess"), ("develop", "Develop"), ("apply", "Apply"), ("reassess", "Re-assess")], db_index=True, default="develop", max_length=20),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="programsession",
            name="planned_protocols",
            field=models.ManyToManyField(blank=True, related_name="planned_in_sessions", to="kpis.kpiprotocol"),
        ),
        migrations.CreateModel(
            name="AthleteGoal",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                ("term", models.CharField(choices=[("short", "Short term"), ("long", "Long term")], db_index=True, max_length=10)),
                ("specific", models.TextField(help_text="S: what exactly will the athlete achieve?")),
                ("baseline_value", models.DecimalField(blank=True, decimal_places=4, max_digits=12, null=True)),
                ("target_value", models.DecimalField(blank=True, decimal_places=4, max_digits=12, null=True)),
                ("achievable_notes", models.TextField(blank=True, help_text="A: why this is realistic")),
                ("relevant_notes", models.TextField(blank=True, help_text="R: why it matters for this athlete")),
                ("target_date", models.DateField(blank=True, help_text="T: by when", null=True)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("active", "Active"), ("achieved", "Achieved"), ("revised", "Revised"), ("dropped", "Dropped")], db_index=True, default="draft", max_length=20)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("athlete", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="goals", to="athletes.athlete")),
                ("carried_from", models.ForeignKey(blank=True, help_text="The goal in the previous cycle this one continues (history is never overwritten).", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="carried_to", to="programs.athletegoal")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("cycle", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="goals", to="programs.programcycle")),
                ("measurable_metric", models.ForeignKey(blank=True, help_text="M: the metric that measures it (optional).", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="goals", to="kpis.metricdefinition")),
                ("pillar", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="goals", to="kpis.kpidomain")),
            ],
            options={"db_table": "athlete_goal", "ordering": ["cycle", "term", "pillar", "id"]},
        ),
        migrations.AddIndex(
            model_name="athletegoal",
            index=models.Index(fields=["cycle", "status"], name="goal_cycle_status_idx"),
        ),
    ]
