"""Programme enrolment from the athlete workflow (not the admin): pick a tier, start the Program and its cycle 1.

Rules: one active programme per athlete; the tier cannot be changed here once a programme is active (contact an admin);
Basic / Intermediate templates are drafts (inactive) that only superusers can choose; Elite is open to centre staff.
Centre staff of the athlete's centre and superusers may start programmes; mentors may not (the views check that).
"""
from __future__ import annotations

from django.db import transaction

from .. import models as pm
from . import cycles

TIER_LABELS = dict(pm.ProgramTierChoices.choices)
ACTIVE_STATUSES = ("draft", "active")


def active_programme(athlete):
    return (pm.Program.objects.filter(athlete=athlete, is_active=True, status__in=ACTIVE_STATUSES)
            .select_related("template").order_by("-start_date", "-id").first())


def _templates(tier, user):
    qs = pm.ProgramTemplate.objects.filter(tier=tier)
    if not (user is not None and user.is_superuser):
        qs = qs.filter(is_active=True)  # draft templates stay hidden from centre staff
    # the AlphaMinds template first (the legacy renamed ones are older, inactive rows)
    return sorted(qs, key=lambda t: (not t.name.startswith("AlphaMinds"), not t.is_active, t.pk))


def available_tiers(user):
    """[(tier, label)] this user may pick: tiers that have a usable template for them."""
    return [(t, TIER_LABELS[t]) for t in ("basic", "intermediate", "elite") if _templates(t, user)]


def template_for(tier, user):
    found = _templates(tier, user)
    if not found:
        raise ValueError("That programme tier is not available to you.")
    return found[0]


@transaction.atomic
def start_programme(athlete, enrollment, tier, start_date, user):
    """Program + cycle 1 (assessing) for the athlete. Raises ValueError with a plain-language reason."""
    if active_programme(athlete) is not None:
        raise ValueError("This athlete already has an active programme. The tier cannot be changed here: contact an admin.")
    template = template_for(tier, user)
    program = pm.Program.objects.create(athlete=athlete, enrollment=enrollment, template=template, status="active",
                                        start_date=start_date)
    cycle = cycles.start_first_cycle(program, start_date)
    latest = athlete.mtq_assessments.filter(is_active=True).order_by("-completed_on", "-id").first()
    if latest is not None:  # an MTQPlus assessment uploaded before the programme counts in cycle 1
        session = latest.sessions.filter(is_active=True).first()
        if session is not None:
            cycles.attach_session_to_cycle(session, cycle)
    if tier == "elite":  # a summary drafted before the programme existed joins cycle 1
        from . import summary_workflow

        for s in pm.AthleteSummary.objects.for_athlete(athlete).filter(cycle__isnull=True):
            summary_workflow.link_to_cycle(s)
    return program


def programme_card(athlete, user, urls):
    """What the athlete page shows for the programme: tier, cycle, stage, the baseline checklist and the next actions.
    `urls`: {"mtq_upload": ..., "book": ..., "summary": ...}"""
    program = active_programme(athlete)
    if program is None:
        return None
    cycle = program.current_cycle
    card = {"program": program, "tier": TIER_LABELS.get(program.template.tier, program.template.tier),
            "draft": program.template.review_status != "confirmed", "cycle": cycle, "checklist": None, "next": []}
    if cycle is None:
        return card
    from kpis.services.method_kpis import MTQPLUS_CODE

    checklist = cycles.baseline_checklist(cycle)
    for p in checklist["pillars"]:
        for item in p["missing"]:
            item["url"] = urls["mtq_upload"] if item["code"] == MTQPLUS_CODE else urls["book"]
            item["action"] = "Upload MTQPlus reports" if item["code"] == MTQPLUS_CODE else "Book assessment"
    card["checklist"] = checklist
    stage = cycle.stage
    if stage == "assessing":
        card["next"].append("Complete the baseline assessments listed below. The cycle moves to the next step when they are all done.")
    elif stage == "interpretation":
        card["next"].append("Write and approve the athlete summary (MTQPlus), then the cycle can move to goal setting.")
    else:
        card["next"].append("Continue with the cycle in the next step: goals, plan and calendar are set by an admin for now.")
    return card
