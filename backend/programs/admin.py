from django.contrib import admin, messages
from django.utils.html import format_html, format_html_join

from .models import AthleteGoal, Program, ProgramCycle, ProgramSession, ProgramTemplate
from .services import cycles as cycle_rules


# ── Program Template ──────────────────────────────────────────────────────────

@admin.register(ProgramTemplate)
class ProgramTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "tier", "program_type", "duration_weeks", "sessions_per_week", "is_active")
    list_filter = ("tier", "is_active")
    search_fields = ("name",)
    filter_horizontal = ("protocols",)
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        ("Core", {"fields": ("tier", "name", "program_type", "description", "is_active")}),
        ("Cycle", {"fields": ("duration_weeks", "sessions_per_week", "default_cycle_plan")}),
        ("Baseline", {
            "fields": ("baseline_requirements", "protocols"),
            "description": "The baseline is complete when every protocol listed per pillar has a completed "
                           "assessment, however many visits that takes.",
        }),
        ("Metadata", {"fields": ("metadata",), "classes": ("collapse",)}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )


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
