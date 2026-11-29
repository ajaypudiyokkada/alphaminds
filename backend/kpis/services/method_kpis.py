"""AlphaMinds Method, Step 1: pillar names/slugs, metric kinds + scoring flags, Application metrics.

Everything here is idempotent and written against an `apps`-like registry, so the same code runs
inside a data migration (historical models) and from `manage.py seed_method` (real models, used on a
fresh deploy AFTER the data dump is loaded). With no KPI domains in the database it does nothing,
so it can never collide with a dump that is loaded later.

Scoring rule (built in Step 2): a pillar score uses only metrics with kind=assessment and
counts_in_score=True, weighted by score_weight, lower-is-better flipped. Anything whose direction or
meaning is unclear is left at counts_in_score=False and reported by `classification_report`.
"""
import re
from collections import Counter, defaultdict
from decimal import Decimal

HIGHER, LOWER = "higher_better", "lower_better"

# (legacy code, website name, website slug, display order). Matches core/pillars.py.
# `code` is never changed: framework and protocol codes are built from it and the Excel importer looks it up.
PILLARS = [
    ("identity-purpose", "Personality Growth", "personality-growth", 1),
    ("cognitive-performance", "Cognitive Performance", "cognitive-performance", 2),
    ("emotional-regulation", "Emotional Regulation", "emotional-regulation", 3),
    ("adapatability-flexibility", "Adaptability & Resilience", "adaptability-resilience", 4),
    ("social-connectedness", "Social Connectedness", "social-connectedness", 5),
]

IMPORTANCE_WEIGHTS = {"low": Decimal("0.5"), "medium": Decimal("1"), "high": Decimal("1.5"), "critical": Decimal("2")}


# ── 1. Pillars ────────────────────────────────────────────────────────────────

def seed_domains(apps):
    """Rename to the website names, add slug + order, create Social Connectedness. Keeps all data."""
    KPIDomain = apps.get_model("kpis", "KPIDomain")
    if not KPIDomain.objects.exists():
        return 0
    changed = 0
    for legacy_code, name, slug, order in PILLARS:
        d = (KPIDomain.objects.filter(slug=slug).first()
             or KPIDomain.objects.filter(code=legacy_code).first()
             or KPIDomain.objects.filter(code=slug).first())
        if d is None:
            d = KPIDomain(code=slug if legacy_code == slug else legacy_code)
        before = (d.name, d.slug, d.display_order)
        d.name, d.slug, d.display_order = name, slug, order
        d.is_active = True
        d.save()
        changed += before != (name, slug, order)
    return changed


# ── 2. Metric kind, counting flag, direction ─────────────────────────────────

SETTING_NAMES = {  # supporting raw values and test settings: kept for context, never scored
    "no. of attempts", "number of pods", "variant", "distraction", "base speed", "motion type", "speed variant",
    "prediction time", "visible duration", "total trials", "reverse mode", "session duration", "number of disc",
    "total questions", "total target count", "total count", "duration", "phase 1 memory span", "phase 2 memory span",
}
DESCRIPTIVE_NAMES = {  # free text descriptions, not performance
    "language name", "instument name", "music type", "vocal type", "drawing form", "breathing type",
    "resonance frequency", "my feelings level 1", "my feelings level 2", "my feelings level 3", "fluency",
}
DERIVED_NAMES = {  # computed from other metrics in the same protocol: counting them would double count
    "best reaction time", "worst reactio time", "worst reaction time", "total completion time",
}
DERIVED_RE = [
    re.compile(r"^attempt \d+ reaction time$"),                       # individual attempts
    re.compile(r"^(completion time|steps) in (first|second|third) maze$"),  # per-maze parts
    re.compile(r"^(exceptional|excellent|fair|okay|poor) \("),        # distance buckets
]
# (framework, metric) and (protocol, metric) pairs that are an overall of their sub-scores
OVERALL_OF_SUBSCORES = {("MTQ Assessment", "overall mental toughness"), ("visualedge", "vision edge")}
# Meaning or direction cannot be settled from the data alone: not counted until confirmed
UNSURE = {
    ("fastpacedfactcheck", "false count"), ("fastpacedfactcheck", "true count"),
    ("alternating attention", "total time"),
    ("mental hiit", "alphapeak"), ("mental hiit", "current level"), ("mental hiit", "total score"),
}
NUMERIC = {"integer", "decimal"}


def infer_direction(name):
    n = name.lower()
    if n in ("time in focus calm", "hold time"):
        return HIGHER
    if re.search(r"error|mistake|wrong|miss|hint|steps|moves|reaction time|response time|completion time|planning time", n):
        return LOWER
    if re.search(r"accuracy|correct|hit count|score|span|percentile|orientation|confidence|control|force|fev|fvc|"
                 r"hrv|coherence|alignment|convergence|divergence|depth|recognition|tracking|alphapeak|"
                 r"max targets|mazes completed", n):
        return HIGHER
    return None


def classify(fw, proto, name, dtype):
    """Return (kind, counts_in_score, direction_or_None, reason). `direction` None = leave as stored."""
    n, p, f = name.strip().lower(), proto.strip().lower(), fw.strip()
    if f == "Application":
        return "application", False, None, "application"
    if (n in ("training minutes", "training hours") or f in ("Eye Strengthening", "Meditation")
            or (p == "mental hiit" and n == "duration") or n == "breathing time"
            or "practise" in p or "practice" in p):
        return "training", False, None, "training"
    if f in ("Myers-Briggs Type Indicator", "SMART Goal"):
        return "assessment", False, None, "not scored (subjective)"
    if (p, n) in OVERALL_OF_SUBSCORES:
        return "assessment", False, HIGHER, "derived overall"
    if (p, n) in UNSURE:
        return "assessment", False, None, "unsure"
    if f == "MTQ Assessment":
        if (f, n) in OVERALL_OF_SUBSCORES:
            return "assessment", False, HIGHER, "derived overall"
        return "assessment", True, HIGHER, "counts"
    if n in DERIVED_NAMES or any(r.match(n) for r in DERIVED_RE):
        return "assessment", False, None, "supporting (derived or part of a counted value)"
    if n in SETTING_NAMES or n in DESCRIPTIVE_NAMES:
        return "assessment", False, None, "supporting (setting or description)"
    if p.startswith("focus calm") and n == "total time":
        return "assessment", False, None, "supporting (setting or description)"
    if dtype not in NUMERIC:
        return "assessment", False, None, "text type"
    direction = infer_direction(name)
    if direction is None:
        return "assessment", False, None, "unsure"
    return "assessment", True, direction, "counts"


def weight_for(importance):
    return IMPORTANCE_WEIGHTS.get((importance or "").strip().lower(), Decimal("1"))


def seed_metric_kinds(apps):
    """Set metric_kind, counts_in_score, score_weight and (for counting metrics) the direction."""
    Metric = apps.get_model("kpis", "MetricDefinition")
    changed = 0
    qs = Metric.objects.select_related("protocol__framework__domain")
    for m in qs:
        fw, proto = m.protocol.framework.name, m.protocol.name
        kind, counts, direction, _ = classify(fw, proto, m.name, m.value_data_type)
        m.metric_kind, m.counts_in_score = kind, counts
        m.score_weight = weight_for(m.importance)
        if counts and direction:
            m.interpretation_direction = direction
            m.is_higher_better = direction == HIGHER
        m.save()
        changed += 1
    return changed


# ── 3. Application metrics (metadata only) ───────────────────────────────────

def _metric(Metric, protocol, code, name, dtype, units, order, **kw):
    obj, _ = Metric.objects.update_or_create(
        code=code,
        defaults=dict(
            protocol=protocol, name=name, label=name, value_data_type=dtype, units=units, display_order=order,
            metric_kind="application", counts_in_score=False, score_weight=Decimal("1"),
            interpretation_direction=kw.get("direction", ""),
            is_higher_better={HIGHER: True, LOWER: False}.get(kw.get("direction", ""), None),
            min_value=kw.get("min"), max_value=kw.get("max"), is_required=False,
        ),
    )
    return obj


def seed_application_metrics(apps):
    KPIDomain = apps.get_model("kpis", "KPIDomain")
    Framework = apps.get_model("kpis", "KPIFramework")
    Protocol = apps.get_model("kpis", "KPIProtocol")
    Metric = apps.get_model("kpis", "MetricDefinition")
    made = 0
    for d in KPIDomain.objects.exclude(slug__isnull=True):
        fw, _ = Framework.objects.get_or_create(
            code=f"{d.slug}-application",
            defaults=dict(domain=d, name="Application", display_order=99,
                          description="How well the athlete applies this pillar in training and competition."),
        )
        pr, _ = Protocol.objects.get_or_create(
            code=f"{d.slug}-application-ratings",
            defaults=dict(framework=fw, name="Application", display_order=1, source_type="manual",
                          capture_mode="manual", description="Coach and athlete ratings of real-life application."),
        )
        base = pr.code
        _metric(Metric, pr, f"{base}-coach-rating", "Coach rating", "integer", "Scale (1-10)", 1,
                direction=HIGHER, min=1, max=10)
        _metric(Metric, pr, f"{base}-athlete-self-rating", "Athlete self-rating", "integer", "Scale (1-10)", 2,
                direction=HIGHER, min=1, max=10)
        _metric(Metric, pr, f"{base}-notes", "Notes", "text", "Text", 3)
        made += 3
        if d.slug == "social-connectedness":
            _metric(Metric, pr, f"{base}-teamwork", "Teamwork (coach rating)", "integer", "Scale (1-10)", 4,
                    direction=HIGHER, min=1, max=10)
            _metric(Metric, pr, f"{base}-community-scenario-sessions", "Community / scenario sessions", "integer",
                    "Count", 5, direction=HIGHER, min=0)
            _metric(Metric, pr, f"{base}-nature-activities", "Nature activities", "integer", "Count", 6,
                    direction=HIGHER, min=0)
            made += 3
    return made


def seed_kpis(apps):
    """Run every KPI step. Safe to repeat."""
    Domain = apps.get_model("kpis", "KPIDomain")
    if not Domain.objects.exists():
        return {}
    out = {"domains_changed": seed_domains(apps)}
    out["application_metrics"] = seed_application_metrics(apps)
    out["metrics_classified"] = seed_metric_kinds(apps)
    return out


# ── Reporting ────────────────────────────────────────────────────────────────

def classification_report(apps):
    """Per pillar kind counts, plus the lists the coach team has to confirm."""
    Metric = apps.get_model("kpis", "MetricDefinition")
    table = defaultdict(Counter)
    unsure, text_type, changed_dir, to_confirm = [], [], [], []
    for m in Metric.objects.select_related("protocol__framework__domain").order_by("id"):
        dom = m.protocol.framework.domain
        key = dom.name
        fw, proto = m.protocol.framework.name, m.protocol.name
        table[key][m.metric_kind] += 1
        table[key]["counting"] += int(m.counts_in_score)
        _, _, _, reason = classify(fw, proto, m.name, m.value_data_type)
        label = f"{key} / {fw} / {proto} / {m.name}"
        if reason == "unsure":
            unsure.append(label + f"  [stored direction: {m.interpretation_direction or 'blank'}]")
        elif reason == "text type":
            text_type.append(label + f"  [units: {m.units or '-'}]")
    return {"table": {k: dict(v) for k, v in table.items()}, "unsure": unsure, "text_type": text_type}
