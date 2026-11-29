"""AlphaMinds Method, Step 1: program templates. Idempotent, works inside a data migration or `seed_method`.

Does nothing on an empty KPI table, so it cannot collide with a data dump loaded afterwards.
"""

# The proposed Elite baseline: every protocol a complete baseline needs, per pillar.
# The number of assessment VISITS is deliberately not fixed anywhere: the baseline is complete when every
# protocol listed here has a completed assessment, however many visits that takes.
# Draft - pending SME: pillars 2 to 5.
# Not listed on purpose: MTQ "Overall" (derived from the sub-scales), SMART Goal (done in goal setting),
# meditation and eye drills (training), Application ratings (collected during training).
ELITE_BASELINE_REQUIREMENTS = {
    # D-019: Elite personality = AQR MTQPlus only (the 4 Cs; Overall is derived from them).
    "personality-growth": [
        "identity-purpose-mtq-assessment-commitment",
        "identity-purpose-mtq-assessment-control",
        "identity-purpose-mtq-assessment-challenge",
        "identity-purpose-mtq-assessment-confidence",
    ],
    "cognitive-performance": [
        "cognitive-performance-cognitive-vision-visualedge",
        "cognitive-performance-reaction-time-f1-reaction-time-test",
        "cognitive-performance-reaction-time-auditory-reaction-time-test",
        "cognitive-performance-reaction-time-large-number-reaction-time",
        "cognitive-performance-focus-attention-neurotrackerscore",
        "cognitive-performance-focus-attention-stroop-test",
        "cognitive-performance-focus-attention-sustained-attention-to-response-test-sart",
        "cognitive-performance-focus-attention-divided-attention-multitasking",
        "cognitive-performance-working-memory-digital-span-text",
        "cognitive-performance-working-memory-visual-working-memory-span-text",
        "cognitive-performance-planning-problem-solving-maze-test",
        "cognitive-performance-planning-problem-solving-tower-of-hanoi-text",
        "cognitive-performance-prediction-motion-prediction-test",
        "cognitive-performance-cognitive-flexibility-trail-making-test-tmt",
    ],
    "emotional-regulation": [
        "emotional-regulation-breathing-lung-test",
        "emotional-regulation-breathing-inhale-strength",
        "emotional-regulation-breathing-exhale-strength",
        "emotional-regulation-breathing-lung-depth-empty-hold",
        "emotional-regulation-breathing-lung-elevation-full-hold",
        "emotional-regulation-breathing-heart-based-breathing",
        "emotional-regulation-emotional-awareness-emotion-awareness-test",
        "emotional-regulation-emotional-awareness-emotion-awareness-level",
    ],
    "adaptability-resilience": [
        "adapatability-flexibility-intuition-right-brain-flipacoin",
        "adapatability-flexibility-intuition-right-brain-twocardsmode",
        "adapatability-flexibility-intuition-right-brain-threecardsmode",
        "adapatability-flexibility-intuition-right-brain-redgreenballlevel1",
        "adapatability-flexibility-balance-right-left-brain-physical-balance",
    ],
    # Social Connectedness is tracked through Application ratings, not assessments.
    "social-connectedness": [],
}

def elite_requirements():
    return {slug: {"protocols": list(codes), "optional": False} for slug, codes in ELITE_BASELINE_REQUIREMENTS.items()}


def elite_reassessment_requirements():
    """The baseline list, but MTQPlus is optional at re-assessment (it is paid; not forced every cycle)."""
    out = elite_requirements()
    out["personality-growth"]["optional"] = True
    return out


ELITE_CYCLE_PLAN = {
    "cycle_weeks": 12,
    "sessions_per_week": 2,
    "phase_weeks": {"develop": 7, "apply": 4, "reassess": 1},
    "assess_visits": None,
    "status": "draft - pending SME",
    "note": "A starting point only; the coach adjusts it per athlete. The number of assessment visits is not "
            "fixed: the baseline is complete when every required protocol has a completed assessment.",
}

# D-019: Basic and Intermediate use the 16-type personality profile (called "Personality type profile" to users).
TYPE_PROFILE_PROTOCOLS = [
    "identity-purpose-myers-briggs-type-indicator-energy-orientation",
    "identity-purpose-myers-briggs-type-indicator-information-processing",
    "identity-purpose-myers-briggs-type-indicator-decision-making",
    "identity-purpose-myers-briggs-type-indicator-lifestyle-approach",
]
OTHER_PILLARS = ["cognitive-performance", "emotional-regulation", "adaptability-resilience", "social-connectedness"]

# Draft templates, all pending the SME. Durations are placeholders (the field is required).
LOWER_TIERS = {
    "intermediate": dict(name="AlphaMinds Intermediate Program", optional=False, weeks=12, per_week=1),
    "basic": dict(name="AlphaMinds Basic Program", optional=True, weeks=4, per_week=1),
}


def requirements_for(personality, optional=False):
    """Requirements in the stored shape. Pillars with nothing chosen yet are empty (pending SME)."""
    out = {"personality-growth": {"protocols": list(personality), "optional": optional}}
    for slug in OTHER_PILLARS:
        out[slug] = {"protocols": [], "optional": False}
    return out


# Old MTQ-driven templates: kept (nothing references them) but switched off.
LEGACY_TEMPLATES = {
    "one_off": ("basic", "one-off sessions"),
    "3_month": ("intermediate", "3-month program"),
    "6_month": ("elite", "6-month intensive"),
}


def seed_programs(apps):
    Domain = apps.get_model("kpis", "KPIDomain")
    Protocol = apps.get_model("kpis", "KPIProtocol")
    Template = apps.get_model("programs", "ProgramTemplate")
    if not Domain.objects.exists():
        return {}

    legacy = 0
    for t in Template.objects.filter(program_type__in=list(LEGACY_TEMPLATES)):
        tier, label = LEGACY_TEMPLATES[t.program_type]
        t.tier, t.program_type, t.is_active = tier, label, False
        t.save()
        legacy += 1

    elite, created = Template.objects.get_or_create(
        tier="elite", name="AlphaMinds Elite Program",
        defaults=dict(duration_weeks=12, sessions_per_week=2),
    )
    elite.program_type = "12-week cycles"
    elite.description = (
        "The Elite athlete program: assess every pillar, set goals, build a personal plan, train week by week, "
        "then re-assess and start the next cycle."
    )
    elite.duration_weeks = ELITE_CYCLE_PLAN["cycle_weeks"]
    elite.sessions_per_week = ELITE_CYCLE_PLAN["sessions_per_week"]
    elite.baseline_requirements = elite_requirements()
    elite.review_status = "draft_pending_sme"
    elite.reassessment_requirements = elite_reassessment_requirements()
    elite.default_cycle_plan = ELITE_CYCLE_PLAN
    elite.is_active = True
    elite.save()
    codes = [c for codes in ELITE_BASELINE_REQUIREMENTS.values() for c in codes]
    found = list(Protocol.objects.filter(code__in=codes))
    elite.protocols.set(found)

    # Basic / Intermediate: draft templates with the personality type profile; other pillars pending SME.
    for tier, cfg in LOWER_TIERS.items():
        t, _ = Template.objects.get_or_create(
            tier=tier, name=cfg["name"], defaults=dict(duration_weeks=cfg["weeks"], sessions_per_week=cfg["per_week"]),
        )
        t.program_type = "draft - pending SME"
        t.description = ("Draft, pending the SME. Personality is assessed with the personality type profile; "
                         "the other pillars are not defined yet.")
        t.baseline_requirements = requirements_for(TYPE_PROFILE_PROTOCOLS, optional=cfg["optional"])
        t.reassessment_requirements = t.baseline_requirements
        t.default_cycle_plan = {"status": "draft - pending SME"}
        t.review_status = "draft_pending_sme"
        t.is_active = False
        t.save()
        t.protocols.set(Protocol.objects.filter(code__in=TYPE_PROFILE_PROTOCOLS))
    return {"elite_created": created, "legacy_templates": legacy,
            "protocols_linked": len(found), "protocols_missing": sorted(set(codes) - {p.code for p in found})}
