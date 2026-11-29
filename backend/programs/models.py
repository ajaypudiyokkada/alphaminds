"""Elite programs and the AlphaMinds Method cycle (see docs/METHOD.md).

Master data:        ProgramTemplate (what an Elite program requires, a suggested cycle plan).
Transactional data: Program (the athlete's long-running Elite enrolment), ProgramCycle (one turn of the
                    Method), ProgramSession (a scheduled visit in a cycle), AthleteGoal (SMART goals per cycle).
Stage rules live in programs/services/cycles.py, not in views or models.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models

from core.models import TimeStampedActiveModel


class ProgramTierChoices(models.TextChoices):
    BASIC = "basic", "Basic"
    INTERMEDIATE = "intermediate", "Intermediate"
    ELITE = "elite", "Elite Athlete"


class ProgramStatusChoices(models.TextChoices):
    DRAFT = "draft", "Draft"
    ACTIVE = "active", "Active"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class CycleStageChoices(models.TextChoices):
    ASSESSING = "assessing", "1. Assess"
    GOAL_SETTING = "goal_setting", "2. Goal setting"
    PLANNING = "planning", "3. Program"
    IN_TRAINING = "in_training", "4. Calendar (in training)"
    REASSESSING = "reassessing", "5. Re-assess"
    COMPLETED = "completed", "Completed"


# Order of the stages; a cycle only ever moves to the next one.
CYCLE_STAGE_ORDER = [c.value for c in CycleStageChoices]


class SessionPhaseChoices(models.TextChoices):
    ASSESS = "assess", "Assess"
    DEVELOP = "develop", "Develop"
    APPLY = "apply", "Apply"
    REASSESS = "reassess", "Re-assess"


class ProgramSessionStatusChoices(models.TextChoices):
    SCHEDULED = "scheduled", "Scheduled"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"
    NO_SHOW = "no_show", "No Show"


class GoalTermChoices(models.TextChoices):
    SHORT = "short", "Short term"
    LONG = "long", "Long term"


class GoalStatusChoices(models.TextChoices):
    DRAFT = "draft", "Draft"
    ACTIVE = "active", "Active"
    ACHIEVED = "achieved", "Achieved"
    REVISED = "revised", "Revised"
    DROPPED = "dropped", "Dropped"


# ── Program Template (master data) ───────────────────────────────────────────

class ProgramTemplate(TimeStampedActiveModel):
    tier = models.CharField(max_length=20, choices=ProgramTierChoices.choices, db_index=True)
    name = models.CharField(max_length=255)
    program_type = models.CharField(
        max_length=50, blank=True,
        help_text="Plain duration label for display, e.g. '12-week cycles'. The tier is the identifier.",
    )
    description = models.TextField(blank=True)
    duration_weeks = models.PositiveIntegerField(help_text="Weeks in one cycle")
    sessions_per_week = models.PositiveIntegerField(default=1)
    protocols = models.ManyToManyField(
        "kpis.KPIProtocol",
        related_name="program_templates",
        blank=True,
        help_text="Every protocol this template can use (the baseline-required ones for Elite).",
    )
    baseline_requirements = models.JSONField(
        default=dict, blank=True,
        help_text="{pillar_slug: [protocol codes]}: the baseline is complete when every one has a completed "
                  "assessment, however many visits that takes.",
    )
    default_cycle_plan = models.JSONField(
        default=dict, blank=True,
        help_text="Suggested weeks / sessions per cycle. A starting point only; the coach adjusts it.",
    )
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "program_template"
        ordering = ["tier", "name"]
        constraints = [
            models.UniqueConstraint(fields=["tier", "name"], name="program_template_tier_name_uq"),
        ]

    def __str__(self):
        return self.name

    @property
    def total_sessions(self):
        return self.duration_weeks * self.sessions_per_week


# ── Program (the athlete's long-running Elite enrolment) ─────────────────────

class Program(TimeStampedActiveModel):
    athlete = models.ForeignKey("athletes.Athlete", on_delete=models.CASCADE, related_name="programs")
    enrollment = models.ForeignKey(
        "athletes.AthleteEnrollment", on_delete=models.SET_NULL, null=True, blank=True, related_name="programs",
    )
    template = models.ForeignKey(ProgramTemplate, on_delete=models.PROTECT, related_name="programs")
    status = models.CharField(max_length=20, choices=ProgramStatusChoices.choices, default=ProgramStatusChoices.DRAFT)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "program"
        ordering = ["-start_date", "-id"]
        indexes = [models.Index(fields=["athlete", "status"], name="program_ath_status_idx")]

    def __str__(self):
        return f"{self.athlete} / {self.template} ({self.start_date})"

    @property
    def current_cycle(self):
        return self.cycles.order_by("-cycle_number").first()


# ── Program Cycle (one turn of the Method) ───────────────────────────────────

class ProgramCycle(TimeStampedActiveModel):
    program = models.ForeignKey(Program, on_delete=models.CASCADE, related_name="cycles")
    cycle_number = models.PositiveIntegerField()
    stage = models.CharField(
        max_length=20, choices=CycleStageChoices.choices, default=CycleStageChoices.ASSESSING, db_index=True,
        help_text="Changed only through programs.services.cycles, which enforces the stage rules.",
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    focus_pillars = models.ManyToManyField("kpis.KPIDomain", related_name="focus_cycles", blank=True)
    plan_notes = models.TextField(blank=True)
    baseline_source = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="next_cycles",
        help_text="Previous cycle whose re-assessment is this cycle's baseline (empty for cycle 1).",
    )

    class Meta:
        db_table = "program_cycle"
        ordering = ["program", "cycle_number"]
        constraints = [
            models.UniqueConstraint(fields=["program", "cycle_number"], name="program_cycle_number_uq"),
        ]

    def __str__(self):
        return f"{self.program.athlete} / cycle {self.cycle_number} ({self.get_stage_display()})"


# ── Program Session (a visit in a cycle) ─────────────────────────────────────

class ProgramSession(TimeStampedActiveModel):
    cycle = models.ForeignKey(ProgramCycle, on_delete=models.CASCADE, related_name="sessions")
    session_number = models.PositiveIntegerField()
    phase = models.CharField(max_length=20, choices=SessionPhaseChoices.choices, db_index=True)
    scheduled_date = models.DateField(db_index=True)
    status = models.CharField(
        max_length=20, choices=ProgramSessionStatusChoices.choices, default=ProgramSessionStatusChoices.SCHEDULED,
    )
    planned_protocols = models.ManyToManyField("kpis.KPIProtocol", related_name="planned_in_sessions", blank=True)
    coach_notes = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    # One visit can hold many assessments: see AssessmentSession.program_session (assessments app).

    class Meta:
        db_table = "program_session"
        ordering = ["cycle", "session_number"]
        indexes = [models.Index(fields=["cycle", "scheduled_date"], name="progsess_cycle_date_idx")]
        constraints = [
            models.UniqueConstraint(fields=["cycle", "session_number"], name="progsess_unique_number"),
        ]

    def __str__(self):
        return f"{self.cycle} / {self.get_phase_display()} #{self.session_number} ({self.scheduled_date})"


# ── Athlete goal (SMART, per cycle) ──────────────────────────────────────────

class AthleteGoal(TimeStampedActiveModel):
    cycle = models.ForeignKey(ProgramCycle, on_delete=models.CASCADE, related_name="goals")
    athlete = models.ForeignKey("athletes.Athlete", on_delete=models.CASCADE, related_name="goals")
    pillar = models.ForeignKey("kpis.KPIDomain", on_delete=models.PROTECT, related_name="goals")
    term = models.CharField(max_length=10, choices=GoalTermChoices.choices, db_index=True)
    specific = models.TextField(help_text="S: what exactly will the athlete achieve?")
    measurable_metric = models.ForeignKey(
        "kpis.MetricDefinition", on_delete=models.SET_NULL, null=True, blank=True, related_name="goals",
        help_text="M: the metric that measures it (optional).",
    )
    baseline_value = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    target_value = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    achievable_notes = models.TextField(blank=True, help_text="A: why this is realistic")
    relevant_notes = models.TextField(blank=True, help_text="R: why it matters for this athlete")
    target_date = models.DateField(null=True, blank=True, help_text="T: by when")
    status = models.CharField(
        max_length=20, choices=GoalStatusChoices.choices, default=GoalStatusChoices.DRAFT, db_index=True,
    )
    carried_from = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="carried_to",
        help_text="The goal in the previous cycle this one continues (history is never overwritten).",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "athlete_goal"
        ordering = ["cycle", "term", "pillar", "id"]
        indexes = [models.Index(fields=["cycle", "status"], name="goal_cycle_status_idx")]

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.cycle_id and self.athlete_id and self.cycle.program.athlete_id != self.athlete_id:
            raise ValidationError("The goal's athlete must be the athlete of the cycle's program.")

    def __str__(self):
        return f"{self.athlete} / {self.pillar} / {self.get_term_display()}: {self.specific[:40]}"
