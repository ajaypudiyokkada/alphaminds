"""AlphaMinds Method, Step 1: program templates. Idempotent, works inside a data migration or `seed_method`.

Does nothing on an empty KPI table, so it cannot collide with a data dump loaded afterwards.
"""

# The proposed Elite baseline: every protocol a complete baseline needs, per pillar.
# The number of assessment VISITS is deliberately not fixed anywhere: the baseline is complete when every
# protocol listed here has a completed assessment, however many visits that takes.
# Not listed on purpose: MTQ "Overall" (derived from the sub-scales), SMART Goal (done in goal setting),
# meditation and eye drills (training), Application ratings (collected during training).
ELITE_BASELINE_REQUIREMENTS = {
    "personality-growth": [
        "identity-purpose-mtq-assessment-commitment",
        "identity-purpose-mtq-assessment-control",
        "identity-purpose-mtq-assessment-challenge",
        "identity-purpose-mtq-assessment-confidence",
        "identity-purpose-myers-briggs-type-indicator-energy-orientation",
        "identity-purpose-myers-briggs-type-indicator-information-processing",
        "identity-purpose-myers-briggs-type-indicator-decision-making",
        "identity-purpose-myers-briggs-type-indicator-lifestyle-approach",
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

ELITE_CYCLE_PLAN = {
    "cycle_weeks": 12,
    "sessions_per_week": 2,
    "phase_weeks": {"develop": 7, "apply": 4, "reassess": 1},
    "assess_visits": None,
    "note": "A starting point only; the coach adjusts it per athlete. The number of assessment visits is not "
            "fixed: the baseline is complete when every required protocol has a completed assessment.",
}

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
    elite.baseline_requirements = ELITE_BASELINE_REQUIREMENTS
    elite.default_cycle_plan = ELITE_CYCLE_PLAN
    elite.is_active = True
    elite.save()
    codes = [c for codes in ELITE_BASELINE_REQUIREMENTS.values() for c in codes]
    found = list(Protocol.objects.filter(code__in=codes))
    elite.protocols.set(found)
    return {"elite_created": created, "legacy_templates": legacy,
            "protocols_linked": len(found), "protocols_missing": sorted(set(codes) - {p.code for p in found})}
