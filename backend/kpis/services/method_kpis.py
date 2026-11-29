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

from core.seeding import seed_set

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
        fields = seed_set(d, {"name": name, "slug": slug, "display_order": order})
        d.save()
        changed += bool(fields)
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
# Pending the subject-matter expert: not counted until confirmed
UNSURE = {
    ("fastpacedfactcheck", "false count"), ("fastpacedfactcheck", "true count"),
}
# Direction is settled, but the time is probably a setting / task length, so it does not count
DIRECTION_ONLY = {("alternating attention", "total time"): LOWER}

# Social Connectedness has no tests, so it is scored from the coach's ratings. These two are coach
# assessments (kind=assessment) even though they sit in the Application framework.
COACH_SCORED_CODES = {
    "social-connectedness-application-ratings-coach-rating",
    "social-connectedness-application-ratings-teamwork",
}

# Metrics that were stored as text but are numbers. (protocol, metric) -> (new type, direction, counts, units).
# `new type` None = keep as text (what is stored is unclear). The type only changes when every stored
# value parses; `counts` only applies once the metric is numeric. Headline values count, settings do not.
TEXT_NUMERIC_PLAN = {
    ("chess", "level"): ("integer", HIGHER, False, "Level"),
    ("chess", "mistakes"): ("integer", LOWER, True, "Count"),
    ("chess", "total time"): ("decimal", LOWER, True, "Minutes"),
    ("crossword", "level"): ("integer", HIGHER, False, "Level"),
    ("crossword", "word count"): ("integer", HIGHER, True, "Count"),
    ("crossword", "total time"): ("decimal", LOWER, True, "Minutes"),
    ("crossword", "hints used"): ("integer", LOWER, True, "Count"),
    ("crossword", "completed"): (None, HIGHER, False, None),
    ("crossword", "total score"): ("decimal", HIGHER, True, "Score"),
    ("puzzles", "level"): ("integer", HIGHER, False, "Level"),
    ("puzzles", "completion"): (None, HIGHER, False, None),
    ("puzzles", "total time"): ("decimal", LOWER, True, "Minutes"),
    ("word search", "level"): ("integer", HIGHER, False, "Level"),
    ("word search", "mistakes"): ("integer", LOWER, True, "Count"),
    ("word search", "total time"): ("decimal", LOWER, True, "Minutes"),
    ("sudoko", "level"): ("integer", HIGHER, False, "Level"),
    ("sudoko", "mistakes"): ("integer", LOWER, True, "Count"),
    ("sudoko", "total time"): ("decimal", LOWER, True, "Minutes"),
    ("eyeonball", "level"): ("integer", HIGHER, False, "Level"),
    ("physical balance", "max time"): ("decimal", HIGHER, True, "Seconds"),  # hold time: longer is better
    ("emotion awareness level", "leas level"): ("integer", HIGHER, True, "Level"),
    ("n-back test", "level"): (None, HIGHER, False, None),  # stored values look like "2-Back"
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
            or p == "mental hiit" or n == "breathing time"
            or "practise" in p or "practice" in p):
        return "training", False, None, "training"
    if f in ("Myers-Briggs Type Indicator", "SMART Goal"):
        return "assessment", False, None, "not scored (subjective)"
    if f == "MTQ Assessment":  # Personality Growth is shown as a profile, never turned into a 0-100 score
        return "assessment", False, HIGHER, "profile (not scored)"
    if (p, n) in OVERALL_OF_SUBSCORES:
        return "assessment", False, HIGHER, "derived overall"
    if (p, n) in UNSURE:
        return "assessment", False, None, "unsure"
    if (p, n) in DIRECTION_ONLY:
        return "assessment", False, DIRECTION_ONLY[(p, n)], "supporting (setting or description)"
    if (p, n) in TEXT_NUMERIC_PLAN:
        _, direction, counts, _ = TEXT_NUMERIC_PLAN[(p, n)]
        if dtype in NUMERIC:
            return "assessment", counts, direction, "converted"
        return "assessment", False, direction, "text type"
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
        if m.code in COACH_SCORED_CODES:
            kind, counts, direction = "assessment", True, HIGHER
        values = {"metric_kind": kind, "counts_in_score": counts, "score_weight": weight_for(m.importance)}
        if direction:
            values["interpretation_direction"] = direction
            values["is_higher_better"] = direction == HIGHER
        fields = seed_set(m, values)
        m.save()  # also stores the seeded record
        changed += bool(fields)
    return changed


def _parse_number(text, integer):
    t = (text or "").strip().replace(",", "")
    try:
        return int(t) if integer else Decimal(t)
    except (ValueError, ArithmeticError):
        return None


def convert_text_numeric(apps):
    """Turn text-typed numeric metrics into integer/decimal, migrating stored values into numeric_value.

    A metric is converted only when EVERY stored value parses; otherwise it stays text. Returns
    {"converted": [...], "kept_text": [(label, reason)]}."""
    Metric = apps.get_model("kpis", "MetricDefinition")
    Value = apps.get_model("assessments", "AssessmentMetricValue")
    out = {"converted": [], "kept_text": []}
    for m in Metric.objects.filter(value_data_type__in=["text", "integer", "decimal"]).select_related(
            "protocol__framework__domain"):
        plan = TEXT_NUMERIC_PLAN.get((m.protocol.name.strip().lower(), m.name.strip().lower()))
        if not plan:
            continue
        new_type, _, _, units = plan
        if m.value_data_type != "text":  # converted on an earlier run: only make sure the units label is right
            if units:
                seed_set(m, {"units": units})
                m.save()
            continue
        recorded_type = (m.metadata or {}).get("seeded", {}).get("value_data_type")
        if recorded_type and recorded_type != '"text"':  # an admin set it back to text on purpose: leave it
            continue
        label = f"{m.protocol.framework.domain.name} / {m.protocol.name} / {m.name}"
        if new_type is None:
            out["kept_text"].append((label, "what is stored is unclear (yes/no, percent or a label)"))
            continue
        integer = new_type == "integer"
        rows = list(Value.objects.filter(metric_definition=m))
        parsed = [(r, _parse_number(r.text_value, integer)) for r in rows]
        bad = [r.text_value for r, v in parsed if v is None]
        if bad:
            out["kept_text"].append((label, f"stored value(s) {bad[:3]} are not numbers"))
            continue
        for r, v in parsed:
            r.numeric_value, r.text_value, r.value_data_type = v, "", new_type
            if units:
                r.units = units
            r.save()
        seed_set(m, {"value_data_type": new_type, **({"units": units} if units else {})})
        m.save()
        out["converted"].append((label, new_type, len(rows)))
    return out


# ── 3. Application metrics (metadata only) ───────────────────────────────────

def _metric(Metric, protocol, code, name, dtype, units, order, **kw):
    obj, _ = Metric.objects.get_or_create(
        code=code, defaults=dict(protocol=protocol, name=name, label=name, value_data_type=dtype, units=units),
    )
    values = dict(
        name=name, label=name, value_data_type=dtype, units=units, display_order=order,
        metric_kind="application", counts_in_score=False, score_weight=Decimal("1"),
        interpretation_direction=kw.get("direction", ""),
        is_higher_better={HIGHER: True, LOWER: False}.get(kw.get("direction", ""), None),
        min_value=kw.get("min"), max_value=kw.get("max"), is_required=False,
    )
    if code in COACH_SCORED_CODES:  # kind / counting / direction of these belong to seed_metric_kinds
        for f in ("metric_kind", "counts_in_score", "interpretation_direction", "is_higher_better"):
            values.pop(f)
    seed_set(obj, values)
    obj.save()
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


# MTQPlus: Overall, the 4 Cs and the 8 factors. Codes of the existing factor metrics never change.
MTQ_FW = "MTQ Assessment"
MTQ_PREFIX = "identity-purpose-mtq-assessment"
MTQ_FACTOR_NAMES = {  # code suffix -> official factor name
    "control-control-life": "Life Control",
    "control-control-self": "Emotional Control",
    "commitment-goal-orientation": "Goal Orientation",
    "commitment-achievement-orientation": "Achievement Orientation",
    "challenge-risk-orientation": "Risk Orientation",
    "challenge-learning-orientation": "Learning Orientation",
    "confidence-confidence-abilities": "Confidence in Abilities",
    "confidence-confidence-interpersonal": "Interpersonal Confidence",
}
MTQ_CS = ["control", "commitment", "challenge", "confidence"]


MTQPLUS_CODE = MTQ_PREFIX + "-mtqplus"  # the ONE protocol of an MTQPlus assessment (all 13 values)
MTQ_OLD_PROTOCOLS = [f"{MTQ_PREFIX}-{x}" for x in ("overall", "control", "commitment", "challenge", "confidence")]
MTQ_REPORT_ORDER = [  # the 13 metrics in the order of the AQR Summary page
    "overall-overall-mental-toughness", "control-c-score", "control-control-self", "control-control-life",
    "commitment-c-score", "commitment-goal-orientation", "commitment-achievement-orientation",
    "challenge-c-score", "challenge-risk-orientation", "challenge-learning-orientation",
    "confidence-c-score", "confidence-confidence-abilities", "confidence-confidence-interpersonal",
]


def consolidate_mtq_protocol(apps):
    """One protocol "MTQPlus" holds all 13 MTQ metrics (they used to be spread over five per-C protocols, which made an
    MTQPlus assessment show up as five sessions). Metric codes do not change. The old protocols are kept, inactive, because
    old sessions still point at them. Safe to repeat."""
    Framework = apps.get_model("kpis", "KPIFramework")
    Protocol = apps.get_model("kpis", "KPIProtocol")
    Metric = apps.get_model("kpis", "MetricDefinition")
    fw = Framework.objects.filter(name=MTQ_FW).first()
    if fw is None:
        return 0
    proto, _ = Protocol.objects.get_or_create(
        code=MTQPLUS_CODE,
        defaults=dict(framework=fw, name="MTQPlus", display_order=0, source_type="import", capture_mode="manual",
                      description="One MTQPlus assessment: Overall, the 4 Cs and the 8 factors (STEN 1 to 10)."),
    )
    old_ids = set(Protocol.objects.filter(code__in=MTQ_OLD_PROTOCOLS).values_list("id", flat=True))
    moved = 0
    for i, suffix in enumerate(MTQ_REPORT_ORDER, 1):
        m = Metric.objects.filter(code=f"{MTQ_PREFIX}-{suffix}").first()
        if m is not None and m.protocol_id in old_ids:
            m.protocol, m.display_order = proto, i
            m.save()
            moved += 1
    for p in Protocol.objects.filter(id__in=old_ids, is_active=True):
        if not p.metrics.exists():
            p.is_active = False
            p.save()
    return moved


def seed_mtq(apps):
    """Official MTQPlus names, a score for each of the 4 Cs, and STEN 1-10 on every MTQ metric."""
    Metric = apps.get_model("kpis", "MetricDefinition")
    Protocol = apps.get_model("kpis", "KPIProtocol")
    Value = apps.get_model("assessments", "AssessmentMetricValue")
    renamed = 0
    for suffix, name in MTQ_FACTOR_NAMES.items():
        m = Metric.objects.filter(code=f"{MTQ_PREFIX}-{suffix}").first()
        if m:
            renamed += bool(seed_set(m, {"name": name, "label": name}))
            m.save()
    added = 0
    for c in MTQ_CS:
        proto = Protocol.objects.filter(code=f"{MTQ_PREFIX}-{c}").first()
        if not proto:
            continue
        name = f"{c.capitalize()} (C score)"
        obj, made = Metric.objects.get_or_create(
            code=f"{MTQ_PREFIX}-{c}-c-score",
            defaults=dict(protocol=proto, name=name, label=name, value_data_type="integer", units="STEN",
                          display_order=0, metric_kind="assessment", counts_in_score=False,
                          interpretation_direction=HIGHER, is_higher_better=True, is_required=False),
        )
        added += made
    mtq = Metric.objects.filter(protocol__framework__name=MTQ_FW)
    for m in mtq:
        # kind and counts_in_score are owned by seed_metric_kinds (it already classified every MTQ metric)
        seed_set(m, {"units": "STEN", "min_value": Decimal("1"), "max_value": Decimal("10")})
        m.save()
    Value.objects.filter(metric_definition__in=mtq, units="Scale (1-10)").update(units="STEN")
    moved = consolidate_mtq_protocol(apps)
    return {"renamed": renamed, "c_scores_added": added, "mtq_metrics": mtq.count(), "moved_to_mtqplus": moved}


def mtq_structure(apps):
    """The MTQ data as stored: Overall, the 4 Cs (with their factors), and the protocol that holds them. For the report."""
    Metric = apps.get_model("kpis", "MetricDefinition")
    by = {m.code: m for m in Metric.objects.filter(protocol__framework__name=MTQ_FW).select_related("protocol")}

    def fmt(code):
        m = by.get(f"{MTQ_PREFIX}-{code}")
        if m is None:
            return f"({code}: missing)"
        rng = f", {int(m.min_value)}-{int(m.max_value)}" if m.min_value is not None else ""
        return f"{m.name} [{m.units}{rng}]"

    proto = {m.protocol.name for m in by.values()}
    lines = [f"MTQPlus (protocol: {', '.join(sorted(proto))})",
             f"  Overall Mental Toughness: {fmt('overall-overall-mental-toughness')}"]
    groups = {"control": ["control-control-self", "control-control-life"], "commitment": ["commitment-goal-orientation", "commitment-achievement-orientation"],
              "challenge": ["challenge-risk-orientation", "challenge-learning-orientation"],
              "confidence": ["confidence-confidence-abilities", "confidence-confidence-interpersonal"]}
    for c, factors in groups.items():
        lines.append(f"  {c.capitalize()}: {fmt(c + '-c-score')}")
        lines += [f"      factor {fmt(f)}" for f in factors]
    return lines


def seed_kpis(apps):
    """Run every KPI step. Safe to repeat."""
    Domain = apps.get_model("kpis", "KPIDomain")
    if not Domain.objects.exists():
        return {}
    out = {"domains_changed": seed_domains(apps)}
    out["application_metrics"] = seed_application_metrics(apps)
    out["text_converted"] = len(convert_text_numeric(apps)["converted"])  # before classifying: it needs the types
    out["metrics_classified"] = seed_metric_kinds(apps)
    out["mtq"] = seed_mtq(apps)
    return out


# ── Reporting ────────────────────────────────────────────────────────────────

def classification_report(apps):
    """Per pillar kind counts, plus the lists the coach team has to confirm."""
    Metric = apps.get_model("kpis", "MetricDefinition")
    table = defaultdict(Counter)
    unsure, text_type, converted = [], [], []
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
        elif reason == "converted":
            converted.append(f"{label}  [{m.value_data_type}, {m.units or '-'}, {m.interpretation_direction}, "
                             f"{'counts' if m.counts_in_score else 'does not count'}]")
    return {"table": {k: dict(v) for k, v in table.items()}, "unsure": unsure, "text_type": text_type,
            "converted": converted}
