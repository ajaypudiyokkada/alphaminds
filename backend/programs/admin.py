import json

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.widgets import FilteredSelectMultiple
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from kpis.models import KPIProtocol

from .models import (
    AthleteGoal, AthleteSummary, CycleReport, CycleReview, Program, ProgramCycle, ProgramSession, ProgramTemplate,
    ReportDownloadLog, SummaryStatusChoices,
)
from .services import cycles as cycle_rules


# ── Program Template ──────────────────────────────────────────────────────────

class ProtocolChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.framework.name} / {obj.name}"


def _pillar_field(label):
    return ProtocolChoiceField(
        queryset=KPIProtocol.objects.none(), required=False, to_field_name="code", label=label,
        widget=FilteredSelectMultiple(label, False),
    )


PILLAR_CHOICES = [
    ("personality-growth", "Personality Growth"), ("cognitive-performance", "Cognitive Performance"),
    ("emotional-regulation", "Emotional Regulation"), ("adaptability-resilience", "Adaptability & Resilience"),
    ("social-connectedness", "Social Connectedness"),
]


class ProgramTemplateAdminForm(forms.ModelForm):
    """Edit baseline_requirements and reassessment_requirements as one protocol multi-select per pillar plus an
    "optional pillars" list each. They are saved into the same JSON fields
    ({pillar_slug: {"protocols": [codes], "optional": bool}})."""

    # (pillar slug, baseline field, re-assessment field). The five pillars are fixed (core/pillars.py).
    PILLAR_FIELDS = [(slug, "required_" + slug.replace("-", "_")) for slug, _ in PILLAR_CHOICES]
    REASSESS_FIELDS = [(slug, "reassess_" + slug.replace("-", "_")) for slug, _ in PILLAR_CHOICES]

    for _slug, _label in PILLAR_CHOICES:
        locals()["required_" + _slug.replace("-", "_")] = _pillar_field(_label)
        locals()["reassess_" + _slug.replace("-", "_")] = _pillar_field(_label)
    optional_pillars = forms.MultipleChoiceField(
        required=False, widget=forms.CheckboxSelectMultiple, label="Optional pillars (baseline)", choices=PILLAR_CHOICES,
        help_text="An optional pillar is still listed on the checklist but never blocks a stage.",
    )
    reassess_optional_pillars = forms.MultipleChoiceField(
        required=False, widget=forms.CheckboxSelectMultiple, label="Optional pillars (re-assessment)",
        choices=PILLAR_CHOICES,
        help_text="Elite: Personality Growth is optional so a paid MTQPlus is not forced every cycle.",
    )
    del _slug, _label

    class Meta:
        model = ProgramTemplate
        fields = "__all__"

    # (field list, optional-field name, JSON attribute, requirements() flag)
    SETS = [
        ("PILLAR_FIELDS", "optional_pillars", "baseline_requirements", False),
        ("REASSESS_FIELDS", "reassess_optional_pillars", "reassessment_requirements", True),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for fields_attr, optional_name, _, reassessment in self.SETS:
            current = self.instance.requirements(reassessment=reassessment) if self.instance.pk else {}
            self.initial[optional_name] = [s for s, r in current.items() if r["optional"]]
            for slug, name in getattr(self, fields_attr):
                field = self.fields[name]
                field.queryset = (
                    KPIProtocol.objects.filter(framework__domain__slug=slug, is_active=True)
                    .select_related("framework")
                    .order_by("framework__display_order", "framework__name", "display_order", "name")
                )
                field.help_text = ("Protocols that must have a completed assessment for the "
                                   + ("re-assessment" if reassessment else "baseline") + " of this pillar.")
                self.initial[name] = list(current.get(slug, {}).get("protocols", []))

    def save(self, commit=True):
        for fields_attr, optional_name, attr, reassessment in self.SETS:
            if reassessment and not self.instance.reassessment_requirements:
                data = self.instance.requirements(reassessment=True)  # falls back to the baseline
            else:
                data = self.instance.requirements(reassessment=reassessment)
            optional = set(self.cleaned_data.get(optional_name, []))
            for slug, name in getattr(self, fields_attr):
                chosen = [p.code for p in self.cleaned_data.get(name, [])]
                old = data.get(slug, {}).get("protocols", [])
                kept = [c for c in old if c in chosen]  # keep the existing order
                data[slug] = {"protocols": kept + [c for c in chosen if c not in kept], "optional": slug in optional}
            setattr(self.instance, attr, data)
        return super().save(commit=commit)


@admin.register(ProgramTemplate)
class ProgramTemplateAdmin(admin.ModelAdmin):
    form = ProgramTemplateAdminForm
    list_display = ("name", "tier", "review_status", "program_type", "duration_weeks", "sessions_per_week", "is_active")
    list_filter = ("tier", "review_status", "is_active")
    search_fields = ("name",)
    filter_horizontal = ("protocols",)
    readonly_fields = ("baseline_requirements_view", "reassessment_requirements_view", "created_at", "updated_at")
    fieldsets = (
        ("Core", {"fields": ("tier", "name", "program_type", "description", "review_status", "is_active")}),
        ("Cycle (default length: draft, pending SME)", {"fields": ("duration_weeks", "sessions_per_week", "default_cycle_plan")}),
        ("Baseline: required assessments per pillar", {
            "fields": tuple(name for _, name in ProgramTemplateAdminForm.PILLAR_FIELDS)
                      + ("optional_pillars", "baseline_requirements_view"),
            "description": "DRAFT, pending SME: pillars 2 to 5 for Elite and everything for Basic / Intermediate. "
                           "Elite personality is MTQ only; Basic / Intermediate use the personality type profile. "
                           "The baseline is complete when every protocol chosen here has a completed assessment, "
                           "however many visits that takes. Choose protocols per pillar; the saved value is "
                           "shown read-only below.",
        }),
        ("Re-assessment: required assessments per pillar", {
            "fields": tuple(name for _, name in ProgramTemplateAdminForm.REASSESS_FIELDS)
                      + ("reassess_optional_pillars", "reassessment_requirements_view"),
            "description": "What must be re-assessed before a cycle can be completed. Elite: the baseline list with "
                           "Personality Growth optional. If MTQ is not re-taken, the next cycle's interpretation uses "
                           "the latest MTQ on record.",
        }),
        ("Protocols this template uses", {"fields": ("protocols",), "classes": ("collapse",)}),
        ("Metadata", {"fields": ("metadata",), "classes": ("collapse",)}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    @admin.display(description="Saved value (JSON)")
    def baseline_requirements_view(self, obj):
        return format_html("<pre style='margin:0'>{}</pre>", json.dumps(obj.baseline_requirements or {}, indent=2))


    @admin.display(description="Saved value (JSON)")
    def reassessment_requirements_view(self, obj):
        return format_html("<pre style='margin:0'>{}</pre>", json.dumps(obj.reassessment_requirements or {}, indent=2))


# ── Program ───────────────────────────────────────────────────────────────────

class ProgramCycleInline(admin.TabularInline):
    model = ProgramCycle
    extra = 0
    fields = ("cycle_number", "stage", "start_date", "end_date", "baseline_source")
    readonly_fields = ("stage",)
    show_change_link = True


@admin.register(Program)
class ProgramAdmin(admin.ModelAdmin):
    list_display = ("athlete", "template", "status", "start_date", "current_stage", "is_active")
    list_filter = ("template__tier", "status", "is_active")
    search_fields = ("athlete__full_name", "notes")
    autocomplete_fields = ("athlete", "enrollment")
    readonly_fields = ("created_at", "updated_at")
    inlines = [ProgramCycleInline]
    actions = ["start_first_cycle"]
    fieldsets = (
        ("Context", {"fields": ("athlete", "enrollment", "template", "status", "is_active")}),
        ("Schedule", {"fields": ("start_date", "end_date")}),
        ("Notes", {"fields": ("notes",)}),
        ("Metadata", {"fields": ("metadata",), "classes": ("collapse",)}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    @admin.display(description="Current stage")
    def current_stage(self, obj):
        cycle = obj.current_cycle
        return f"Cycle {cycle.cycle_number}: {cycle.get_stage_display()}" if cycle else "—"

    @admin.action(description="Start cycle 1 (assess)")
    def start_first_cycle(self, request, queryset):
        for program in queryset:
            cycle_rules.start_first_cycle(program)
        self.message_user(request, f"Cycle 1 is in place for {queryset.count()} program(s).")


# ── Program Cycle ─────────────────────────────────────────────────────────────

class ProgramSessionInline(admin.TabularInline):
    model = ProgramSession
    extra = 0
    fields = ("session_number", "phase", "scheduled_date", "status", "coach_notes")
    show_change_link = True


class AthleteGoalInline(admin.StackedInline):
    model = AthleteGoal
    extra = 0
    fk_name = "cycle"
    autocomplete_fields = ("measurable_metric",)
    readonly_fields = ("carried_from", "reviewed_at")
    fields = (
        ("athlete", "pillar", "term", "status"), "specific", "measurable_metric",
        ("baseline_value", "target_value", "target_date"), "achievable_notes", "relevant_notes",
        ("carried_from", "reviewed_at"),
    )


@admin.register(ProgramCycle)
class ProgramCycleAdmin(admin.ModelAdmin):
    list_display = ("program", "cycle_number", "stage", "start_date", "end_date", "is_active")
    list_filter = ("stage", "is_active")
    search_fields = ("program__athlete__full_name",)
    autocomplete_fields = ("program",)
    filter_horizontal = ("focus_pillars",)
    readonly_fields = ("stage", "baseline_checklist_view", "interpretation_view", "created_at", "updated_at")
    inlines = [ProgramSessionInline, AthleteGoalInline]
    actions = ["advance_stage", "complete_cycle"]
    fieldsets = (
        ("Cycle", {"fields": ("program", "cycle_number", "stage", "start_date", "end_date", "is_active")}),
        ("Plan", {"fields": ("focus_pillars", "plan_notes")}),
        ("Baseline", {"fields": ("baseline_source", "baseline_checklist_view")}),
        ("Interpretation, summary and review (Elite)", {"fields": ("interpretation_view",)}),
        ("GROW (goal setting)", {"fields": ("grow_goal", "grow_reality", "grow_options", "grow_way_forward")}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    @admin.display(description="Baseline checklist")
    def baseline_checklist_view(self, obj):
        if not obj.pk:
            return "Save the cycle first."
        checklist = cycle_rules.baseline_checklist(obj)
        rows = format_html_join(
            "", "<li><b>{}</b>: {} done, {} missing{}</li>",
            ((p["name"], len(p["done"]), len(p["missing"]),
              ": " + ", ".join(i["name"] for i in p["missing"]) if p["missing"] else "")
             for p in checklist["pillars"]),
        )
        return format_html("<p><b>{}</b></p><ul>{}</ul>",
                           "Complete" if checklist["complete"] else "Not complete", rows)

    @admin.display(description="Reports, summary, review")
    def interpretation_view(self, obj):
        if not obj.pk:
            return "Save the cycle first."
        summary = AthleteSummary.objects.filter(cycle=obj).first()
        mtq = cycle_rules.latest_mtq(obj)
        if mtq is None:
            mtq_text = "none on record"
        else:
            where = mtq.program_session.cycle.cycle_number if mtq.program_session_id else None
            mtq_text = f"{timezone.localtime(mtq.assessed_on):%d %b %Y}" + (
                f" (taken in cycle {where})" if where else "")
            if where == obj.cycle_number:
                mtq_text += ", taken this cycle"
            elif obj.baseline_source_id:
                mtq_text += ": not re-taken this cycle, so interpretation uses this one"
        return format_html(
            "<ul><li>Latest MTQ on record: {}</li><li>MTQ reports uploaded: {}</li><li>Athlete summary: {}</li><li>Cycle review: {}</li></ul>",
            mtq_text, obj.reports.filter(is_active=True).count(),
            summary.get_status_display() if summary else "not written",
            "done" if CycleReview.objects.filter(cycle=obj).exists() else "not done",
        )

    @admin.action(description="Move to the next stage (checks the stage rules)")
    def advance_stage(self, request, queryset):
        for cycle in queryset:
            try:
                cycle_rules.advance_stage(cycle)
                self.message_user(request, f"{cycle}: moved to {cycle.get_stage_display()}.", messages.SUCCESS)
            except cycle_rules.StageError as exc:
                self.message_user(request, f"{cycle}: not moved. " + " ".join(exc.messages), messages.ERROR)

    @admin.action(description="Complete cycle (needs the re-assessment) and open the next one")
    def complete_cycle(self, request, queryset):
        for cycle in queryset:
            try:
                nxt = cycle_rules.complete_cycle(cycle)
                text = (f"Cycle {nxt.cycle_number} is at {nxt.get_stage_display()}." if nxt
                        else "The review decided to complete the program.")
                self.message_user(request, f"{cycle}: completed. {text}", messages.SUCCESS)
            except cycle_rules.StageError as exc:
                self.message_user(request, f"{cycle}: not completed. " + " ".join(exc.messages), messages.ERROR)


# ── Program Session ───────────────────────────────────────────────────────────

class LinkedAssessmentInline(admin.TabularInline):
    from assessments.models import AssessmentSession as _AS

    model = _AS
    fk_name = "program_session"
    extra = 0
    can_delete = False
    fields = ("protocol", "status", "assessed_on")
    readonly_fields = ("protocol", "status", "assessed_on")
    show_change_link = True
    verbose_name_plural = "Assessments done in this visit"

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ProgramSession)
class ProgramSessionAdmin(admin.ModelAdmin):
    list_display = ("cycle", "session_number", "phase", "scheduled_date", "status", "is_active")
    list_filter = ("phase", "status", "is_active", "scheduled_date")
    search_fields = ("cycle__program__athlete__full_name",)
    autocomplete_fields = ("cycle",)
    filter_horizontal = ("planned_protocols",)
    readonly_fields = ("created_at", "updated_at")
    inlines = [LinkedAssessmentInline]
    fieldsets = (
        ("Core", {"fields": ("cycle", "session_number", "phase", "scheduled_date", "status", "is_active")}),
        ("Plan", {"fields": ("planned_protocols",)}),
        ("Notes", {"fields": ("coach_notes",)}),
        ("Metadata", {"fields": ("metadata",), "classes": ("collapse",)}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )


# ── Athlete Goal ──────────────────────────────────────────────────────────────

@admin.register(AthleteGoal)
class AthleteGoalAdmin(admin.ModelAdmin):
    list_display = ("athlete", "cycle", "pillar", "term", "status", "target_date", "carried_from", "is_active")
    list_filter = ("status", "term", "pillar", "is_active")
    search_fields = ("athlete__full_name", "specific")
    autocomplete_fields = ("athlete", "cycle", "measurable_metric")
    readonly_fields = ("carried_from", "reviewed_at", "created_at", "updated_at")
    fieldsets = (
        ("Goal", {"fields": ("athlete", "cycle", "pillar", "term", "status", "is_active")}),
        ("SMART", {"fields": ("specific", "measurable_metric", "baseline_value", "target_value",
                              "achievable_notes", "relevant_notes", "target_date")}),
        ("History", {"fields": ("carried_from", "created_by", "reviewed_at")}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def save_model(self, request, obj, form, change):
        if not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


# ── Interpretation: reports, summary, review ─────────────────────────────────

def _scoped_to_centre(request, qs, prefix):
    """Non-superusers only see rows of athletes enrolled at their own centre."""
    if request.user.is_superuser:
        return qs
    profile = getattr(request.user, "staff_profile", None)
    if profile is None:
        return qs.none()
    return qs.filter(**{f"{prefix}__enrollments__center": profile.center,
                        f"{prefix}__enrollments__is_active": True}).distinct()


class ReportDownloadInline(admin.TabularInline):
    model = ReportDownloadLog
    extra = 0
    can_delete = False
    fields = ("user", "downloaded_at", "ip_address")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(CycleReport)
class CycleReportAdmin(admin.ModelAdmin):
    """MTQ report PDFs: private. Download only through the permission-checked link."""

    list_display = ("cycle", "report_type", "original_name", "download_link", "created_at")
    list_filter = ("report_type",)
    autocomplete_fields = ("cycle",)
    readonly_fields = ("original_name", "uploaded_by", "download_link", "created_at")
    inlines = [ReportDownloadInline]
    fields = ("cycle", "report_type", "file", "download_link", "original_name", "uploaded_by", "is_active", "created_at")

    def get_queryset(self, request):
        return _scoped_to_centre(request, super().get_queryset(request), "cycle__program__athlete")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.uploaded_by = request.user
        if "file" in form.changed_data and getattr(obj.file, "name", ""):
            obj.original_name = getattr(form.cleaned_data.get("file"), "name", "") or obj.original_name
        super().save_model(request, obj, form, change)

    @admin.display(description="Download")
    def download_link(self, obj):
        if not obj.pk:
            return "-"
        return format_html('<a href="{}">Download (logged)</a>', reverse("report_download", args=[obj.pk]))


class AthleteSummaryAdminForm(forms.ModelForm):
    """Adds the optional import of an existing summary and the acknowledgement of the consistency warnings."""

    import_file = forms.FileField(
        required=False, label="Import an existing summary",
        help_text="A Word file (.docx), a text PDF, or an image (.png / .jpg, kept beside the editor for reference). "
                  "Sections are matched by their headings; anything that does not match goes to the coach notes. "
                  "Scores always come from the AQR reports, never from this file.",
    )
    acknowledge_warnings = forms.BooleanField(
        required=False, label="I have reviewed the consistency warnings above and want to publish anyway")
    warnings_shown_hash = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = AthleteSummary
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .services import summary_import

        inst = self.instance
        w = summary_import.consistency_warnings(inst) if inst.pk and inst.content else []
        h = summary_import.warnings_hash(w)
        self.fields["warnings_shown_hash"].initial = h
        self.fields["acknowledge_warnings"].initial = bool(w) and inst.warnings_ack_hash == h


@admin.register(AthleteSummary)
class AthleteSummaryAdmin(admin.ModelAdmin):
    """The Elite athlete summary. Generate the draft from the MTQPlus scores (or import an existing summary), edit any
    line, preview, then approve. Athletes see it (and its PDF) only once it is approved."""

    form = AthleteSummaryAdminForm
    list_display = ("cycle", "status", "source", "mtq_assessment", "approved_by", "approved_at", "preview_links")
    list_filter = ("status", "source")
    autocomplete_fields = ("cycle",)
    readonly_fields = ("scores", "source", "preview_links", "consistency_view", "reference_view", "approved_by",
                       "approved_at", "created_at", "updated_at")
    actions = ["generate_draft", "approve"]
    fieldsets = (
        ("Cycle", {"fields": ("cycle", "status", "mtq_assessment", "assessor", "source", "approved_by", "approved_at", "is_active")}),
        ("Check before approving", {"fields": ("consistency_view", "acknowledge_warnings", "warnings_shown_hash")}),
        ("MTQPlus summary", {
            "fields": ("preview_links", "scores", "content", "coach_notes"),
            "description": "Use the action 'Generate / refresh the draft from the MTQPlus scores' on the list page, or import an "
                           "existing summary below. Edit any line in the content (it is JSON: change the text between the "
                           "quotes only). The assessor's name and licence number come from the MTQ assessment.",
        }),
        ("Import an existing summary", {"fields": ("import_file", "reference_view", "reference_name")}),
        ("Strengths", {"fields": ("strengths",), "classes": ("collapse",)}),
        ("Response cycle", {"fields": ("response_thoughts", "response_emotions", "response_physical",
                                       "response_behaviour"), "classes": ("collapse",)}),
        ("Development", {"fields": ("development_priorities", "growth_inhibitor_1", "growth_inhibitor_2",
                                    "growth_inhibitor_3"), "classes": ("collapse",)}),
        ("Action framework", {"fields": ("action_notice", "action_choose", "action_reinforce"),
                              "classes": ("collapse",)}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def get_queryset(self, request):
        return _scoped_to_centre(request, super().get_queryset(request), "cycle__program__athlete")

    @admin.display(description="Preview")
    def preview_links(self, obj):
        if not obj.pk or not obj.content:
            return "Not generated yet"
        return format_html('<a href="{}" target="_blank">Preview</a> &nbsp;|&nbsp; <a href="{}">PDF</a>',
                           reverse("summary_view", args=[obj.pk]), reverse("summary_pdf", args=[obj.pk]))

    @admin.display(description="Consistency with the scores")
    def consistency_view(self, obj):
        from .services import summary_import

        if not obj.pk or not obj.content:
            return "Nothing to check yet."
        w = summary_import.consistency_warnings(obj)
        unlinked = summary_import.unlinked_items(obj)
        parts = []
        if w:
            ack = obj.warnings_ack_hash == summary_import.warnings_hash(w)
            parts.append(format_html("<p style='color:#b45309'><b>{} warning(s){}</b></p><ul>{}</ul>", len(w),
                                     " (acknowledged)" if ack else ": tick the box below to approve anyway",
                                     format_html_join("", "<li>{}</li>", ((x,) for x in w))))
        else:
            parts.append(format_html("<p style='color:#15803d'><b>No conflicts with the scores.</b></p>"))
        if unlinked:
            parts.append(format_html("<p>Not linked to a factor (not checked): {}</p>", ", ".join(unlinked)))
        return format_html("{}", format_html_join("", "{}", ((p,) for p in parts)))

    @admin.display(description="Reference")
    def reference_view(self, obj):
        if not obj.pk or not obj.reference_file:
            return "None"
        url = reverse("summary_reference", args=[obj.pk])
        name = obj.reference_name or "reference"
        if name.lower().endswith((".png", ".jpg", ".jpeg")):
            return format_html('<a href="{0}" target="_blank"><img src="{0}" alt="Reference summary" style="max-width:420px;border:1px solid #ccc"></a>', url)
        return format_html('<a href="{}">{}</a> (original imported file)', url, name)

    def _approval_problems(self, obj):
        from .services import mtq_summary, summary_import

        problems = []
        if not obj.content:
            problems.append("generate the summary first")
        name, licence = mtq_summary.assessor_details(obj)
        if not name:
            problems.append("set the MTQ assessment (its assessor is printed on the summary)")
        elif not licence:
            problems.append(f"{name} has no licence number recorded")
        pending = summary_import.warnings_pending(obj) if obj.content else []
        if pending:
            problems.append(f"{len(pending)} consistency warning(s) must be acknowledged (tick the box on the summary page)")
        return problems

    def save_model(self, request, obj, form, change):
        from .services import summary_import

        upload = form.cleaned_data.get("import_file")
        if upload:
            try:
                report = summary_import.import_summary(obj, upload)
                if report["kind"] == "image":
                    self.message_user(request, "Image saved as a reference beside the editor (no text is read from images).", messages.SUCCESS)
                else:
                    self.message_user(request, f"Imported: {', '.join(report['found']) or 'nothing'}. Source: {report['source']}."
                                      + (" Text that matched no section is in the coach notes." if report["coach_notes_added"] else ""),
                                      messages.SUCCESS)
            except (summary_import.ImportError_, ValueError) as exc:
                self.message_user(request, f"Import failed: {' '.join(getattr(exc, 'messages', [str(exc)]))}", messages.ERROR)
        w = summary_import.consistency_warnings(obj) if obj.content else []
        h = summary_import.warnings_hash(w)
        if w and form.cleaned_data.get("acknowledge_warnings"):
            if form.cleaned_data.get("warnings_shown_hash") == h:
                obj.warnings_ack_hash = h
            else:  # the warnings changed during this save (an edit or an import): they have not been reviewed yet
                obj.warnings_ack_hash = ""
                self.message_user(request, "The warnings changed with this save. Review them and tick the box again.", messages.WARNING)
        elif obj.warnings_ack_hash != h:
            obj.warnings_ack_hash = ""
        if obj.status == SummaryStatusChoices.APPROVED and not obj.approved_at:
            problems = self._approval_problems(obj)
            if problems:
                obj.status = SummaryStatusChoices.DRAFT
                self.message_user(request, "Not approved, saved as a draft: " + "; ".join(problems) + ".", messages.ERROR)
            else:
                obj.approved_by, obj.approved_at = request.user, timezone.now()
        elif obj.status != SummaryStatusChoices.APPROVED:
            obj.approved_by = obj.approved_at = None
        super().save_model(request, obj, form, change)

    @admin.action(description="Generate / refresh the draft from the MTQPlus scores")
    def generate_draft(self, request, queryset):
        from .services import mtq_summary

        for s in queryset:
            try:
                mtq_summary.generate(s)
                self.message_user(request, f"{s}: draft generated. Edit, preview, then approve.", messages.SUCCESS)
            except (mtq_summary.MissingScores, ValueError) as exc:
                self.message_user(request, f"{s}: {exc}", messages.ERROR)
        a = mtq_summary.assets()
        if a["missing"]:
            self.message_user(request, "Logo file(s) missing, text names are shown instead: "
                              + ", ".join(a["missing"]), messages.WARNING)

    @admin.action(description="Approve the selected summaries")
    def approve(self, request, queryset):
        for s in queryset.exclude(status=SummaryStatusChoices.APPROVED):
            problems = self._approval_problems(s)
            if problems:
                self.message_user(request, f"{s}: not approved: " + "; ".join(problems) + ".", messages.ERROR)
                continue
            s.status, s.approved_by, s.approved_at = SummaryStatusChoices.APPROVED, request.user, timezone.now()
            s.save()
            self.message_user(request, f"{s}: approved.", messages.SUCCESS)


@admin.register(CycleReview)
class CycleReviewAdmin(admin.ModelAdmin):
    list_display = ("cycle", "decision", "reviewed_by", "reviewed_at")
    list_filter = ("decision",)
    autocomplete_fields = ("cycle",)
    readonly_fields = ("reviewed_by", "reviewed_at", "created_at", "updated_at")
    fieldsets = (
        ("Cycle", {"fields": ("cycle", "decision", "reviewed_by", "reviewed_at", "is_active")}),
        ("Evidence of progress", {"fields": ("coach_observations", "sporting_application_notes",
                                             "athlete_reflection", "application_ratings_summary")}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def get_queryset(self, request):
        return _scoped_to_centre(request, super().get_queryset(request), "cycle__program__athlete")

    def save_model(self, request, obj, form, change):
        if not obj.reviewed_at:
            obj.reviewed_by, obj.reviewed_at = request.user, timezone.now()
        super().save_model(request, obj, form, change)
