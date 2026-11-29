"""Stage rules for the AlphaMinds Method cycle. The ONLY place that moves a cycle between stages.

    assessing -> [interpretation] -> goal_setting -> planning -> in_training -> reassessing -> completed

    interpretation Elite only (other tiers skip it): only when the baseline is complete
    goal_setting  only when every protocol of every non-optional pillar in the template's baseline_requirements
                  has a completed assessment (however many visits that took; the number of visits is never
                  fixed) AND, for Elite, the cycle's AthleteSummary is approved
    planning      only when the cycle has >= 1 active short-term and >= 1 active long-term goal
    in_training   only when the calendar has sessions (develop / apply)
    completed     only when every required protocol has been re-assessed AND a CycleReview exists (re-testing
                  alone is never the only evidence of progress); this closes the cycle, creates the next one
                  (Elite: at interpretation, others: at goal_setting; this re-assessment is its baseline) and
                  carries goals forward. A review decision of "complete the program" ends the program instead.

A "completed assessment" is an AssessmentSession of the athlete with status completed or published, linked
to a ProgramSession of the right cycle and phase. Cycle 1's baseline = its own `assess` visits. A later
cycle's baseline = the `reassess` visits of its baseline_source cycle, so nothing is tested twice.
"""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from assessments.models import AssessmentSession
from core.choices import AssessmentSessionStatusChoices
from kpis.models import KPIDomain, KPIProtocol
from programs.models import (
    CycleReview,
    ProgramTierChoices,
    ReviewDecisionChoices,
    stage_order,
    AthleteGoal,
    AthleteSummary,
    CycleStageChoices as Stage,
    GoalStatusChoices as GoalStatus,
    GoalTermChoices,
    ProgramCycle,
    ProgramSession,
    ProgramSessionStatusChoices,
    SessionPhaseChoices as Phase,
)

DONE_STATUSES = (AssessmentSessionStatusChoices.COMPLETED, AssessmentSessionStatusChoices.PUBLISHED)


class StageError(ValidationError):
    """Raised when a stage change is not allowed. `.messages` explains what is missing."""


# ── Checklists ───────────────────────────────────────────────────────────────

def _checklist(program, visits, reassessment=False, carry_over=False):
    """Per pillar: which required protocols are done and which are still missing.

    reassessment: use the template's reassessment_requirements. carry_over: a protocol in a pillar that was
    optional at the previous re-assessment (Elite: MTQPlus) also counts as done when ANY completed assessment of it
    is on record, so an MTQ that was not re-taken is not asked for again; the latest one is used."""
    required = program.template.requirements(reassessment=reassessment)
    done_codes = set(
        AssessmentSession.objects.filter(
            athlete_id=program.athlete_id, is_active=True, status__in=DONE_STATUSES, program_session__in=visits,
        ).values_list("protocol__code", flat=True)
    )
    if carry_over:
        optional_then = program.template.requirements(reassessment=True)
        carried = [c for slug, r in optional_then.items() if r["optional"] for c in r["protocols"]]
        done_codes |= set(
            AssessmentSession.objects.filter(
                athlete_id=program.athlete_id, is_active=True, status__in=DONE_STATUSES, protocol__code__in=carried,
            ).values_list("protocol__code", flat=True)
        )
    names = dict(KPIProtocol.objects.filter(code__in=[c for r in required.values() for c in r["protocols"]])
                 .values_list("code", "name"))
    order = {d.slug: (d.display_order, d.name) for d in KPIDomain.objects.filter(slug__in=list(required))}
    pillars = []
    for slug in sorted(required, key=lambda s: order.get(s, (99, s))):
        items = [{"code": c, "name": names.get(c, c)} for c in required[slug]["protocols"]]
        done = [i for i in items if i["code"] in done_codes]
        missing = [i for i in items if i["code"] not in done_codes]
        pillars.append({
            "slug": slug, "name": order.get(slug, (0, slug))[1], "required": items,
            "done": done, "missing": missing, "complete": not missing, "optional": required[slug]["optional"],
        })
    # An optional pillar is still listed, but never blocks a stage.
    return {"complete": all(p["complete"] for p in pillars if not p["optional"]), "pillars": pillars}


def baseline_checklist(cycle):
    """The baseline checklist of a cycle: per pillar, required protocols done and still missing."""
    if cycle.baseline_source_id:
        visits = ProgramSession.objects.filter(cycle_id=cycle.baseline_source_id, phase=Phase.REASSESS, is_active=True)
    else:
        visits = ProgramSession.objects.filter(cycle=cycle, phase=Phase.ASSESS, is_active=True)
    return _checklist(cycle.program, visits, carry_over=bool(cycle.baseline_source_id))


def reassessment_checklist(cycle):
    """Same shape, for this cycle's own re-assessment visits, against reassessment_requirements."""
    visits = ProgramSession.objects.filter(cycle=cycle, phase=Phase.REASSESS, is_active=True)
    return _checklist(cycle.program, visits, reassessment=True)


def latest_mtq(cycle):
    """The most recent completed MTQ assessment on record for the cycle's athlete, or None. This is what a
    cycle's interpretation uses when MTQ was not re-taken. Returns the AssessmentSession."""
    return (
        AssessmentSession.objects.filter(
            athlete_id=cycle.program.athlete_id, is_active=True, status__in=DONE_STATUSES,
            protocol__framework__name="MTQ Assessment",
        ).select_related("program_session__cycle").order_by("-assessed_on").first()
    )


def _missing_text(checklist):
    parts = [f"{p['name']}: {', '.join(i['name'] for i in p['missing'])}"
             for p in checklist["pillars"] if p["missing"] and not p["optional"]]
    return "; ".join(parts)


# ── Rules ────────────────────────────────────────────────────────────────────

def calendar_has_sessions(cycle):
    return cycle.sessions.filter(is_active=True, phase__in=(Phase.DEVELOP, Phase.APPLY)).exclude(
        status=ProgramSessionStatusChoices.CANCELLED).exists()


def active_goal_counts(cycle):
    qs = cycle.goals.filter(is_active=True, status=GoalStatus.ACTIVE)
    return qs.filter(term=GoalTermChoices.SHORT).count(), qs.filter(term=GoalTermChoices.LONG).count()


def is_elite(cycle):
    return cycle.program.template.tier == ProgramTierChoices.ELITE


def summary_approved(cycle):
    return AthleteSummary.objects.filter(cycle=cycle, status="approved", is_active=True).exists()


def has_review(cycle):
    return CycleReview.objects.filter(cycle=cycle).exists()


def order_for(cycle):
    return stage_order(cycle.program.template.tier)


def stage_problems(cycle, target):
    """Why `cycle` cannot move to `target` right now (empty list = allowed). Does not change anything."""
    problems = []
    order = order_for(cycle)
    if target not in order:
        return [f"Unknown stage '{target}'."]
    cur, nxt = order.index(cycle.stage), order.index(target)
    if cur == len(order) - 1:
        return ["This cycle is already completed."]
    if nxt != cur + 1:
        return [f"A cycle moves one stage at a time: next is '{order[cur + 1]}'."]
    if target in (Stage.INTERPRETATION, Stage.GOAL_SETTING):
        checklist = baseline_checklist(cycle)
        if not checklist["complete"]:
            problems.append("Baseline is not complete. Still missing: " + _missing_text(checklist) + ".")
        if target == Stage.GOAL_SETTING and is_elite(cycle) and not summary_approved(cycle):
            problems.append("The athlete summary must be written and approved before goal setting.")
    elif target == Stage.PLANNING:
        short, long_ = active_goal_counts(cycle)
        if not short:
            problems.append("Add at least one active short-term goal.")
        if not long_:
            problems.append("Add at least one active long-term goal.")
    elif target == Stage.IN_TRAINING:
        if not calendar_has_sessions(cycle):
            problems.append("The calendar has no training sessions (develop or apply) yet.")
    elif target == Stage.COMPLETED:
        checklist = reassessment_checklist(cycle)
        if not checklist["complete"]:
            problems.append("Re-assessment is not complete. Still missing: " + _missing_text(checklist) + ".")
        if not has_review(cycle):
            problems.append("Add the cycle review (progress review) first: re-testing alone is not enough.")
    return problems


# ── Actions ──────────────────────────────────────────────────────────────────

def attach_session_to_cycle(session, cycle):
    """Count a completed assessment session in the cycle: link it to an 'assess' visit while the cycle is assessing, or a
    'reassess' visit while it is re-assessing (the visit is created for that day if there is none). Other stages: not linked.
    This is how an MTQPlus import satisfies the baseline checklist."""
    from django.db.models import Max

    phase = {Stage.ASSESSING: Phase.ASSESS, Stage.REASSESSING: Phase.REASSESS}.get(cycle.stage)
    if phase is None or session.program_session_id:
        return session.program_session
    day = timezone.localtime(session.assessed_on).date()
    visit = ProgramSession.objects.filter(cycle=cycle, phase=phase, scheduled_date=day, is_active=True).first()
    if visit is None:
        n = (cycle.sessions.aggregate(m=Max("session_number"))["m"] or 0) + 1
        visit = ProgramSession.objects.create(cycle=cycle, session_number=n, phase=phase, scheduled_date=day,
                                              status=ProgramSessionStatusChoices.COMPLETED)
    session.program_session = visit
    session.save(update_fields=["program_session", "updated_at"])
    return visit


def start_first_cycle(program, start_date=None):
    """Cycle 1 starts at assessing. Safe to call twice."""
    cycle = program.cycles.order_by("cycle_number").first()
    if cycle:
        return cycle
    return ProgramCycle.objects.create(
        program=program, cycle_number=1, stage=Stage.ASSESSING, start_date=start_date or program.start_date,
    )


@transaction.atomic
def advance_stage(cycle):
    """Move the cycle to its next stage if the rules allow it, else raise StageError. Returns the cycle
    (for `completed`, use complete_cycle to also get the next cycle)."""
    order = order_for(cycle)
    idx = order.index(cycle.stage)
    if idx == len(order) - 1:
        raise StageError("This cycle is already completed.")
    target = order[idx + 1]
    if target == Stage.COMPLETED:
        complete_cycle(cycle)
        return cycle
    problems = stage_problems(cycle, target)
    if problems:
        raise StageError(problems)
    cycle.stage = target
    cycle.save(update_fields=["stage", "updated_at"])
    return cycle


@transaction.atomic
def complete_cycle(cycle):
    """Close the cycle (only when every required protocol was re-assessed) and open the next one at
    goal_setting, with this re-assessment as its baseline. Active and revised goals are carried over.
    Returns the new cycle (None when the review decided to complete the program). Safe to call twice (returns the existing next cycle)."""
    existing = ProgramCycle.objects.filter(baseline_source=cycle).first()
    if cycle.stage == Stage.COMPLETED and existing:
        return existing
    if cycle.stage != Stage.REASSESSING:
        raise StageError("Only a cycle in the re-assess stage can be completed.")
    problems = stage_problems(cycle, Stage.COMPLETED)
    if problems:
        raise StageError(problems)
    today = timezone.localdate()
    cycle.stage, cycle.end_date = Stage.COMPLETED, today
    cycle.save(update_fields=["stage", "end_date", "updated_at"])
    if cycle.review.decision == ReviewDecisionChoices.COMPLETE:
        program = cycle.program
        program.status, program.end_date = "completed", today
        program.save(update_fields=["status", "end_date", "updated_at"])
        return None
    nxt = ProgramCycle.objects.create(
        program=cycle.program, cycle_number=cycle.cycle_number + 1,
        stage=Stage.INTERPRETATION if is_elite(cycle) else Stage.GOAL_SETTING,
        start_date=today, baseline_source=cycle,
    )
    carry_goals(cycle, nxt)
    return nxt


def carry_goals(old_cycle, new_cycle):
    """Copy ongoing (active) and revised goals into the next cycle. The old rows are left untouched.
    Active goals stay active; revised ones come in as drafts for the coach to confirm."""
    carried = []
    for g in old_cycle.goals.filter(is_active=True, status__in=(GoalStatus.ACTIVE, GoalStatus.REVISED)):
        if g.carried_to.filter(cycle=new_cycle).exists():
            continue
        carried.append(AthleteGoal.objects.create(
            cycle=new_cycle, athlete=g.athlete, pillar=g.pillar, term=g.term, specific=g.specific,
            measurable_metric=g.measurable_metric, baseline_value=g.baseline_value, target_value=g.target_value,
            achievable_notes=g.achievable_notes, relevant_notes=g.relevant_notes, target_date=g.target_date,
            status=GoalStatus.ACTIVE if g.status == GoalStatus.ACTIVE else GoalStatus.DRAFT,
            carried_from=g, created_by=g.created_by,
        ))
    return carried


def review_goal(goal, status):
    """Cycle review: mark a goal achieved, revised or dropped."""
    if status not in (GoalStatus.ACHIEVED, GoalStatus.REVISED, GoalStatus.DROPPED):
        raise StageError("A review outcome is achieved, revised or dropped.")
    goal.status, goal.reviewed_at = status, timezone.now()
    goal.save(update_fields=["status", "reviewed_at", "updated_at"])
    return goal
