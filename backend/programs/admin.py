import json

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.widgets import FilteredSelectMultiple
from django.utils.html import format_html, format_html_join

from kpis.models import KPIProtocol

from .models import AthleteGoal, Program, ProgramCycle, ProgramSession, ProgramTemplate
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


class ProgramTemplateAdminForm(forms.ModelForm):
    """Edit baseline_requirements as one protocol multi-select per pillar. It is still saved into the same
    JSON field ({pillar_slug: [protocol codes]}), so nothing else changes."""

    # (pillar slug, form field name). The five pillars are fixed by design (core/pillars.py).
    PILLAR_FIELDS = [
        ("personality-growth", "required_personality_growth"),
        ("cognitive-performance", "required_cognitive_performance"),
        ("emotional-regulation", "required_emotional_regulation"),
        ("adaptability-resilience", "required_adaptability_resilience"),
        ("social-connectedness", "required_social_connectedness"),
    ]
    required_personality_growth = _pillar_field("Personality Growth")
    required_cognitive_performance = _pillar_field("Cognitive Performance")
    required_emotional_regulation = _pillar_field("Emotional Regulation")
    required_adaptability_resilience = _pillar_field("Adaptability & Resilience")
    required_social_connectedness = _pillar_field("Social Connectedness")

    class Meta:
        model = ProgramTemplate
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        current = (self.instance.baseline_requirements or {}) if self.instance.pk else {}
        for slug, name in self.PILLAR_FIELDS:
            field = self.fields[name]
            field.queryset = (
                KPIProtocol.objects.filter(framework__domain__slug=slug, is_active=True)
                .select_related("framework")
                .order_by("framework__display_order", "framework__name", "display_order", "name")
            )
            field.help_text = "Protocols that must have a completed assessment for the baseline of this pillar."
            self.initial[name] = list(current.get(slug, []))

    def save(self, commit=True):
        data = dict(self.instance.baseline_requirements or {})
        for slug, name in self.PILLAR_FIELDS:
            chosen = [p.code for p in self.cleaned_data.get(name, [])]
            kept = [c for c in data.get(slug, []) if c in chosen]  # keep the existing order
            data[slug] = kept + [c for c in chosen if c not in kept]
        self.instance.baseline_requirements = data
        return super().save(commit=commit)


@admin.register(ProgramTemplate)
class ProgramTemplateAdmin(admin.ModelAdmin):
    form = ProgramTemplateAdminForm
    list_display = ("name", "tier", "program_type", "duration_weeks", "sessions_per_week", "is_active")
    list_filter = ("tier", "is_active")
    search_fields = ("name",)
    filter_horizontal = ("protocols",)
    readonly_fields = ("baseline_requirements_view", "created_at", "updated_at")
    fieldsets = (
        ("Core", {"fields": ("tier", "name", "program_type", "description", "is_active")}),
        ("Cycle", {"fields": ("duration_weeks", "sessions_per_week", "default_cycle_plan")}),
        ("Baseline: required assessments per pillar", {
            "fields": tuple(name for _, name in ProgramTemplateAdminForm.PILLAR_FIELDS) + ("baseline_requirements_view",),
            "description": "The baseline is complete when every protocol chosen here has a completed assessment, "
                           "however many visits that takes. Choose protocols per pillar; the saved value is "
                           "shown read-only below.",
        }),
        ("Protocols this template uses", {"fields": ("protocols",), "classes": ("collapse",)}),
        ("Metadata", {"fields": ("metadata",), "classes": ("collapse",)}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    @admin.display(description="Saved value (JSON)")
    def baseline_requirements_view(self, obj):
        return format_html("<pre style='margin:0'>{}</pre>", json.dumps(obj.baseline_requirements or {}, indent=2))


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
    readonly_fields = ("stage", "baseline_checklist_view", "created_at", "updated_at")
    inlines = [ProgramSessionInline, AthleteGoalInline]
    actions = ["advance_stage", "complete_cycle"]
    fieldsets = (
        ("Cycle", {"fields": ("program", "cycle_number", "stage", "start_date", "end_date", "is_active")}),
        ("Plan", {"fields": ("focus_pillars", "plan_notes")}),
        ("Baseline", {"fields": ("baseline_source", "baseline_checklist_view")}),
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
                self.message_user(request, f"{cycle}: completed. Cycle {nxt.cycle_number} is at goal setting.",
                                  messages.SUCCESS)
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
