import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from core.choices import AssessmentSessionStatusChoices, SourceTypeChoices, ValueDataTypeChoices
from core.models import TimeStampedActiveModel


# Statuses an athlete may see, with full results (single source of truth).
ATHLETE_VISIBLE_STATUSES = [
    AssessmentSessionStatusChoices.PUBLISHED,
    AssessmentSessionStatusChoices.COMPLETED,
]


class AssessmentSessionQuerySet(models.QuerySet):
    def visible_to_athlete(self):
        """The only sessions an athlete may see through the API."""
        return self.filter(is_active=True, status__in=ATHLETE_VISIBLE_STATUSES)


class MTQAssessment(TimeStampedActiveModel):
    """One MTQPlus assessment: the 13 STEN scores read from the AQR Development report, the assessor, and (through
    programs.CycleReport) the uploaded AQR reports. The scores are also stored as ordinary assessment values so the
    rest of the platform can use them; AQR narrative text is never stored."""

    athlete = models.ForeignKey("athletes.Athlete", on_delete=models.CASCADE, related_name="mtq_assessments")
    completed_on = models.DateField(help_text="Completion date printed on the AQR report.")
    scores = models.JSONField(default=dict, help_text="The 13 whole-number STEN scores (1 to 10).")
    # Assessor: an in-house licensed assessor (staff profile) OR an external one.
    assessor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        help_text="In-house licensed assessor (their licence number is on the staff profile).",
    )
    assessor_name = models.CharField("External assessor name", max_length=255, blank=True)
    assessor_organisation = models.CharField("External assessor organisation", max_length=255, blank=True)
    assessor_licence = models.CharField("External assessor licence number", max_length=50, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "mtq_assessment"
        ordering = ["-completed_on", "-id"]

    def assessor_details(self):
        """(name, organisation, licence) of the assessor, in-house or external."""
        u = self.assessor_user
        if u is not None:
            sp = getattr(u, "staff_profile", None)
            return (u.get_full_name() or u.get_username(), "AlphaMinds", sp.mtq_licence_number if sp else "")
        return (self.assessor_name, self.assessor_organisation, self.assessor_licence)

    def clean(self):
        if self.assessor_user_id and (self.assessor_name or self.assessor_licence or self.assessor_organisation):
            raise ValidationError("Choose an in-house assessor OR enter an external one, not both.")
        if not self.assessor_user_id and not (self.assessor_name and self.assessor_licence):
            raise ValidationError("An external assessor needs a name and a licence number.")

    def __str__(self):
        return f"MTQPlus {self.completed_on} / {self.athlete}"


class AssessmentSession(TimeStampedActiveModel):
    objects = AssessmentSessionQuerySet.as_manager()

    session_uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    athlete = models.ForeignKey(
        "athletes.Athlete",
        on_delete=models.CASCADE,
        related_name="assessment_sessions",
    )
    enrollment = models.ForeignKey(
        "athletes.AthleteEnrollment",
        on_delete=models.PROTECT,
        related_name="assessment_sessions",
        null=True,
        blank=True,
    )
    center = models.ForeignKey(
        "orgs.Center",
        on_delete=models.PROTECT,
        related_name="assessment_sessions",
    )
    sport = models.ForeignKey(
        "sports.Sport",
        on_delete=models.PROTECT,
        related_name="assessment_sessions",
    )
    protocol = models.ForeignKey(
        "kpis.KPIProtocol",
        on_delete=models.PROTECT,
        related_name="assessment_sessions",
    )
    # The visit this assessment was done in. One visit (ProgramSession) can hold many assessments.
    program_session = models.ForeignKey(
        "programs.ProgramSession",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assessment_sessions",
    )
    mtq_assessment = models.ForeignKey(
        "assessments.MTQAssessment", on_delete=models.SET_NULL, null=True, blank=True, related_name="sessions",
    )
    assessed_on = models.DateTimeField(db_index=True)
    status = models.CharField(
        max_length=30,
        choices=AssessmentSessionStatusChoices.choices,
        default=AssessmentSessionStatusChoices.DRAFT,
        db_index=True,
    )
    source = models.CharField(
        max_length=50,
        choices=SourceTypeChoices.choices,
        blank=True,
        db_index=True,
    )
    source_reference = models.CharField(max_length=100, blank=True, db_index=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "assessment_session"
        ordering = ["-assessed_on", "-id"]
        indexes = [
            models.Index(fields=["athlete", "assessed_on"], name="assess_sess_ath_date_idx"),
            models.Index(fields=["athlete", "protocol", "assessed_on"], name="assess_sess_ath_proto_idx"),
            models.Index(fields=["center", "sport", "assessed_on"], name="assess_sess_ctx_date_idx"),
            models.Index(fields=["protocol", "assessed_on"], name="assess_sess_proto_date_idx"),
            models.Index(fields=["status", "assessed_on"], name="assess_sess_status_date_idx"),
        ]

    def clean(self):
        if self.enrollment:
            if self.enrollment.athlete_id != self.athlete_id:
                raise ValidationError("Enrollment athlete must match assessment athlete.")
            if self.enrollment.center_id != self.center_id:
                raise ValidationError("Enrollment center must match assessment center.")
            if self.enrollment.sport_id != self.sport_id:
                raise ValidationError("Enrollment sport must match assessment sport.")

    def __str__(self) -> str:
        return f"{self.athlete} / {self.protocol} / {self.assessed_on:%Y-%m-%d %H:%M}"


class AssessmentMetricValue(TimeStampedActiveModel):
    assessment_session = models.ForeignKey(
        "assessments.AssessmentSession",
        on_delete=models.CASCADE,
        related_name="metric_values",
    )
    metric_definition = models.ForeignKey(
        "kpis.MetricDefinition",
        on_delete=models.PROTECT,
        related_name="assessment_values",
    )
    numeric_value = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True, db_index=True)
    text_value = models.TextField(blank=True)
    boolean_value = models.BooleanField(null=True, blank=True, db_index=True)
    date_value = models.DateField(null=True, blank=True, db_index=True)
    json_value = models.JSONField(default=dict, blank=True)
    display_value = models.CharField(max_length=255, blank=True)
    value_data_type = models.CharField(
        max_length=30,
        choices=ValueDataTypeChoices.choices,
        db_index=True,
    )
    units = models.CharField(max_length=50, blank=True)
    sequence_no = models.PositiveIntegerField(default=1, db_index=True)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "assessment_metric_value"
        ordering = ["sequence_no", "id"]
        indexes = [
            models.Index(fields=["assessment_session", "metric_definition"], name="assess_val_sess_metric_idx"),
            models.Index(fields=["metric_definition", "numeric_value"], name="assess_val_metric_num_idx"),
            models.Index(fields=["metric_definition", "value_data_type"], name="assess_val_metric_dtype_idx"),
            models.Index(fields=["metric_definition", "date_value"], name="assess_val_metric_date_idx"),
            models.Index(fields=["metric_definition", "boolean_value"], name="assess_val_metric_bool_idx"),
            models.Index(fields=["sequence_no", "metric_definition"], name="assess_val_seq_metric_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["assessment_session", "metric_definition", "sequence_no"],
                name="assessment_metric_value_unique_seq",
            ),
        ]

    def clean(self):
        populated = 0
        if self.numeric_value is not None:
            populated += 1
        if self.text_value not in ("", None):
            populated += 1
        if self.boolean_value is not None:
            populated += 1
        if self.date_value is not None:
            populated += 1
        if self.json_value not in ({}, None):
            populated += 1

        if populated == 0:
            raise ValidationError("At least one typed value field must be populated.")

        if populated > 1 and self.value_data_type != ValueDataTypeChoices.JSON:
            raise ValidationError("Only one typed value field may be populated unless value_data_type is json.")

        if self.numeric_value is not None and self.metric_definition_id:
            low, high = self.metric_definition.min_value, self.metric_definition.max_value
            if (low is not None and self.numeric_value < low) or (high is not None and self.numeric_value > high):
                raise ValidationError(
                    f"{self.metric_definition.name} must be between {low:g} and {high:g}."
                    if low is not None and high is not None else "Value is outside the allowed range."
                )

    def save(self, *args, **kwargs):
        if not self.value_data_type and self.metric_definition_id:
            self.value_data_type = self.metric_definition.value_data_type
        if not self.units and self.metric_definition_id:
            self.units = self.metric_definition.units

        if not self.display_value:
            if self.numeric_value is not None:
                self.display_value = str(self.numeric_value)
            elif self.text_value:
                self.display_value = self.text_value
            elif self.boolean_value is not None:
                self.display_value = str(self.boolean_value)
            elif self.date_value is not None:
                self.display_value = self.date_value.isoformat()
            elif self.json_value:
                self.display_value = "JSON"

        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.metric_definition} = {self.display_value}"


class MetricChangeLog(models.Model):
    """Who changed which captured metric value, when, and from what to what.

    Written by the staff capture screen on every create / update / clear.
    Rows are never edited or deleted by the app (the admin shows them read-only).
    """

    ACTION_CREATED = "created"
    ACTION_UPDATED = "updated"
    ACTION_CLEARED = "cleared"
    ACTION_CHOICES = [
        (ACTION_CREATED, "Created"),
        (ACTION_UPDATED, "Updated"),
        (ACTION_CLEARED, "Cleared"),
    ]

    assessment_session = models.ForeignKey(
        "assessments.AssessmentSession",
        on_delete=models.CASCADE,
        related_name="metric_change_logs",
    )
    metric_definition = models.ForeignKey(
        "kpis.MetricDefinition",
        on_delete=models.PROTECT,
        related_name="change_logs",
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    changed_at = models.DateTimeField(auto_now_add=True, db_index=True)
    action = models.CharField(max_length=10, choices=ACTION_CHOICES)
    old_value = models.CharField(max_length=255, blank=True)
    new_value = models.CharField(max_length=255, blank=True)
    session_status = models.CharField(max_length=30, blank=True, help_text="Session status at the time of the change.")

    class Meta:
        db_table = "assessment_metric_change_log"
        ordering = ["-changed_at", "-id"]
        indexes = [models.Index(fields=["assessment_session", "changed_at"], name="assess_mcl_sess_time_idx")]

    def __str__(self) -> str:
        return f"{self.metric_definition}: {self.old_value or '∅'} → {self.new_value or '∅'}"
