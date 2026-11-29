"""Elite programs and the AlphaMinds Method cycle (see docs/METHOD.md).

Master data:        ProgramTemplate (what an Elite program requires, a suggested cycle plan).
Transactional data: Program (the athlete's long-running Elite enrolment), ProgramCycle (one turn of the
                    Method), ProgramSession (a scheduled visit in a cycle), AthleteGoal (SMART goals per cycle).
Stage rules live in programs/services/cycles.py, not in views or models.
"""
from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models

from core.models import TimeStampedActiveModel
from core.seeding import PreserveSeedRecord
from core.storage import private_storage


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
    INTERPRETATION = "interpretation", "1b. Interpretation (Elite)"
    GOAL_SETTING = "goal_setting", "2. Goal setting"
    PLANNING = "planning", "3. Program"
    IN_TRAINING = "in_training", "4. Calendar (in training)"
    REASSESSING = "reassessing", "5. Re-assess"
    COMPLETED = "completed", "Completed"


# Order of the stages; a cycle only ever moves to the next one.
CYCLE_STAGE_ORDER = [c.value for c in CycleStageChoices]


def stage_order(tier):
    """Stages a cycle of this tier goes through. Only Elite has the interpretation stage."""
    if tier == ProgramTierChoices.ELITE:
        return CYCLE_STAGE_ORDER
    return [s for s in CYCLE_STAGE_ORDER if s != CycleStageChoices.INTERPRETATION]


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


class ReportTypeChoices(models.TextChoices):
    ASSESSOR = "assessor", "Assessor report"
    COACHING = "coaching", "Coaching report"
    DEVELOPMENT = "development", "Development report"


class SummaryStatusChoices(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"


class ReviewDecisionChoices(models.TextChoices):
    CONTINUE = "continue", "Continue"
    ADJUST = "adjust", "Adjust the plan"
    COMPLETE = "complete_program", "Complete the program"


class TemplateReviewStatus(models.TextChoices):
    DRAFT = "draft_pending_sme", "Draft: pending SME"
    CONFIRMED = "confirmed", "Confirmed by SME"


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

class ProgramTemplate(PreserveSeedRecord, TimeStampedActiveModel):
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
        help_text="{pillar_slug: {'protocols': [codes], 'optional': bool}}: the baseline is complete when every "
                  "protocol of every non-optional pillar has a completed assessment, however many visits that "
                  "takes. An optional pillar never blocks a stage.",
    )
    reassessment_requirements = models.JSONField(
        default=dict, blank=True,
        help_text="Same shape as baseline_requirements: what the re-assessment at the end of a cycle must cover. "
                  "Elite: the baseline list with Personality Growth optional, so a paid MTQPlus is not forced every "
                  "cycle. Empty = same as the baseline.",
    )
    default_cycle_plan = models.JSONField(
        default=dict, blank=True,
        help_text="Suggested weeks / sessions per cycle. A starting point only; the coach adjusts it.",
    )
    review_status = models.CharField(
        max_length=20, choices=TemplateReviewStatus.choices, default=TemplateReviewStatus.DRAFT,
        help_text="Draft templates are never shown to athletes as official. Elite: default cycle length and the "
                  "baseline for pillars 2 to 5 are still pending the SME; all Basic / Intermediate content is draft.",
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

    def requirements(self, reassessment=False):
        """baseline_requirements (or reassessment_requirements, which falls back to the baseline when empty) as
        {slug: {"protocols": [codes], "optional": bool}} (the old plain list shape is still read)."""
        raw = self.baseline_requirements
        if reassessment and self.reassessment_requirements:
            raw = self.reassessment_requirements
        out = {}
        for slug, v in (raw or {}).items():
            if isinstance(v, dict):
                out[slug] = {"protocols": list(v.get("protocols", [])), "optional": bool(v.get("optional"))}
            else:
                out[slug] = {"protocols": list(v), "optional": False}
        return out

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
    # GROW model, used in goal setting (the SMART goals stay in AthleteGoal)
    grow_goal = models.TextField("GROW: Goal", blank=True)
    grow_reality = models.TextField("GROW: Reality", blank=True)
    grow_options = models.TextField("GROW: Options", blank=True)
    grow_way_forward = models.TextField("GROW: Way forward", blank=True)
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


# ── Interpretation (Elite): MTQ reports and the athlete summary ──────────────

MAX_REPORT_BYTES = 10 * 1024 * 1024


def validate_pdf(f):
    """PDF only (extension and the %PDF- header), at most 10 MB."""
    if f.size > MAX_REPORT_BYTES:
        raise ValidationError("The report must be 10 MB or smaller.")
    head = f.read(5)
    f.seek(0)
    if head != b"%PDF-":
        raise ValidationError("Only PDF files are accepted.")


def report_path(instance, filename):
    import uuid

    # Random name: the original name is kept in `original_name`, never used on disk.
    where = instance.cycle_id or f"a{instance.mtq_assessment_id}"
    return f"mtq_reports/{instance.athlete_id}/{where}/{uuid.uuid4().hex}.pdf"


class CycleReport(TimeStampedActiveModel):
    """An MTQ report PDF for one cycle. Private: staff of the athlete's centre and superusers only, through
    programs.views.download_report. Athletes never see these files."""

    cycle = models.ForeignKey(ProgramCycle, on_delete=models.CASCADE, related_name="reports", null=True, blank=True)
    # An uploaded AQR report belongs to the MTQ assessment it came with (see assessments.services.mtq_reports).
    mtq_assessment = models.ForeignKey(
        "assessments.MTQAssessment", on_delete=models.CASCADE, related_name="reports", null=True, blank=True,
    )
    report_type = models.CharField(max_length=20, choices=ReportTypeChoices.choices)
    sha256 = models.CharField(max_length=64, blank=True, db_index=True)
    file = models.FileField(
        upload_to=report_path, storage=private_storage, max_length=255,
        validators=[FileExtensionValidator(["pdf"]), validate_pdf],
    )
    original_name = models.CharField(max_length=255, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        db_table = "program_cycle_report"
        ordering = ["cycle", "report_type", "-created_at"]

    @property
    def athlete_id(self):
        if self.mtq_assessment_id:
            return self.mtq_assessment.athlete_id
        return self.cycle.program.athlete_id if self.cycle_id else None

    @property
    def athlete(self):
        from athletes.models import Athlete

        return Athlete.objects.get(pk=self.athlete_id)

    def clean(self):
        if not self.cycle_id and not self.mtq_assessment_id:
            raise ValidationError("A report belongs to a cycle or to an MTQ assessment.")

    def __str__(self):
        return f"{self.get_report_type_display()} / {self.mtq_assessment or self.cycle}"


class ReportDownloadLog(models.Model):
    report = models.ForeignKey(CycleReport, on_delete=models.CASCADE, related_name="downloads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    downloaded_at = models.DateTimeField(auto_now_add=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = "program_report_download_log"
        ordering = ["-downloaded_at"]

    def __str__(self):
        return f"{self.user} downloaded {self.report} at {self.downloaded_at:%Y-%m-%d %H:%M}"


class AthleteSummaryQuerySet(models.QuerySet):
    def visible_to_athlete(self):
        """The only rows an athlete may see: approved ones."""
        return self.filter(status=SummaryStatusChoices.APPROVED, is_active=True)

    def for_athlete(self, athlete):
        """Summaries of this athlete: through the MTQ assessment they belong to, or the cycle they are linked to."""
        return self.filter(models.Q(mtq_assessment__athlete=athlete) | models.Q(cycle__program__athlete=athlete)).distinct()


class SummarySourceChoices(models.TextChoices):
    GENERATED = "generated", "Generated from the scores"
    IMPORTED = "imported", "Imported from an existing summary"
    MIXED = "mixed", "Mixed (imported and generated)"


def reference_path(instance, filename):
    import os
    import uuid

    ext = os.path.splitext(filename)[1].lower()[:6]
    return f"summary_references/{instance.athlete_id or 'x'}/{uuid.uuid4().hex}{ext}"


class AthleteSummary(TimeStampedActiveModel):
    # The summary belongs to the MTQ assessment (below). It is linked to the Elite cycle once there is one, so a draft never
    # needs a programme; approving it does (see summary_workflow.approval_problems).
    cycle = models.OneToOneField(ProgramCycle, null=True, blank=True, on_delete=models.SET_NULL, related_name="summary")
    strengths = models.TextField(blank=True)
    # Response cycle: thoughts -> emotions -> physical -> behaviour
    response_thoughts = models.TextField(blank=True)
    response_emotions = models.TextField(blank=True)
    response_physical = models.TextField(blank=True)
    response_behaviour = models.TextField(blank=True)
    development_priorities = models.TextField(blank=True)
    # Growth inhibitors: at most 3
    growth_inhibitor_1 = models.CharField(max_length=255, blank=True)
    growth_inhibitor_2 = models.CharField(max_length=255, blank=True)
    growth_inhibitor_3 = models.CharField(max_length=255, blank=True)
    # Action framework: Notice / Choose / Reinforce
    action_notice = models.TextField("Notice", blank=True)
    action_choose = models.TextField("Choose", blank=True)
    action_reinforce = models.TextField("Reinforce", blank=True)
    status = models.CharField(max_length=10, choices=SummaryStatusChoices.choices, default=SummaryStatusChoices.DRAFT,
                              db_index=True)
    # MTQPlus summary (generated from the 13 captured scores, edited by the coach, then approved)
    scores = models.JSONField(default=dict, blank=True, help_text="Snapshot of the 13 STEN scores used to generate it.")
    content = models.JSONField(default=dict, blank=True,
                               help_text="The generated, editable wording. Edit any line before approving.")
    mtq_assessment = models.ForeignKey(
        "assessments.MTQAssessment", on_delete=models.SET_NULL, null=True, blank=True, related_name="summaries",
        help_text="The MTQPlus assessment whose scores this summary uses (its assessor is printed on the summary).",
    )
    assessor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        help_text="Only used when there is no MTQ assessment; otherwise the assessment's assessor is printed.",
    )
    source = models.CharField(max_length=10, choices=SummarySourceChoices.choices, default=SummarySourceChoices.GENERATED)
    coach_notes = models.TextField(
        blank=True, help_text="Internal. Imported text that did not match a section lands here, nothing is dropped.")
    reference_file = models.FileField(
        upload_to=reference_path, storage=private_storage, max_length=255, null=True, blank=True,
        help_text="The imported document (or an image of an existing summary) kept for reference. Staff only.",
    )
    reference_name = models.CharField(max_length=255, blank=True)
    warnings_ack_hash = models.CharField(
        max_length=64, blank=True, help_text="Set when the coach acknowledged the consistency warnings as they stand.")
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    objects = AthleteSummaryQuerySet.as_manager()

    class Meta:
        db_table = "athlete_summary"
        verbose_name_plural = "athlete summaries"

    @property
    def athlete(self):
        if self.mtq_assessment_id:
            return self.mtq_assessment.athlete
        return self.cycle.program.athlete if self.cycle_id else None

    @property
    def athlete_id(self):
        a = self.athlete
        return a.pk if a else None

    @property
    def growth_inhibitors(self):
        return [x for x in (self.growth_inhibitor_1, self.growth_inhibitor_2, self.growth_inhibitor_3) if x]

    @property
    def is_approved(self):
        return self.status == SummaryStatusChoices.APPROVED

    def __str__(self):
        return f"Summary / {self.athlete} ({self.get_status_display()})"


class CycleReview(TimeStampedActiveModel):
    """Progress review at the end of a cycle. Re-testing alone is never the only evidence of progress."""

    cycle = models.OneToOneField(ProgramCycle, on_delete=models.CASCADE, related_name="review")
    coach_observations = models.TextField(blank=True)
    sporting_application_notes = models.TextField(blank=True)
    athlete_reflection = models.TextField(blank=True)
    application_ratings_summary = models.TextField(
        blank=True, help_text="Filled in automatically from the Application ratings later.")
    decision = models.CharField(max_length=20, choices=ReviewDecisionChoices.choices)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "program_cycle_review"

    def __str__(self):
        return f"Review / {self.cycle}: {self.get_decision_display()}"
