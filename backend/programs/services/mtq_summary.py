"""The athlete MTQPlus summary: scores -> rules -> editable content -> HTML (wheel SVG in Python) -> PDF.

Decisions: D-021 (generated from scores with explicit rules and the AlphaMinds content library, edited and approved by
the coach), D-022 (thresholds), D-023 (layout), D-024 (MTQPlus + AQR logos and the licensed-use disclaimer in the
footer). The wording lives in the content library YAML (settings.MTQ_CONTENT_LIBRARY), never in code.
Rules: docs/ALPHAMINDS_INFORMATION_REPOSITORY_v1.1.md section 3.9.
"""
from __future__ import annotations

import base64
import functools
import io
import logging
import math
from datetime import datetime

import yaml
from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

from assessments.models import AssessmentSession
from core.choices import AssessmentSessionStatusChoices

log = logging.getLogger(__name__)

# ── Fixed structure ──────────────────────────────────────────────────────────

FACTORS = [  # also the tie-break order
    "emotional_control", "life_control", "goal_orientation", "achievement_orientation",
    "risk_orientation", "learning_orientation", "confidence_in_abilities", "interpersonal_confidence",
]
GROUPS = ["control", "commitment", "challenge", "confidence"]
FACTOR_GROUP = {
    "emotional_control": "control", "life_control": "control",
    "goal_orientation": "commitment", "achievement_orientation": "commitment",
    "risk_orientation": "challenge", "learning_orientation": "challenge",
    "confidence_in_abilities": "confidence", "interpersonal_confidence": "confidence",
}
_PREFIX = "identity-purpose-mtq-assessment-"
METRIC_CODES = {
    "overall": _PREFIX + "overall-overall-mental-toughness",
    "control": _PREFIX + "control-c-score", "commitment": _PREFIX + "commitment-c-score",
    "challenge": _PREFIX + "challenge-c-score", "confidence": _PREFIX + "confidence-c-score",
    "emotional_control": _PREFIX + "control-control-self", "life_control": _PREFIX + "control-control-life",
    "goal_orientation": _PREFIX + "commitment-goal-orientation",
    "achievement_orientation": _PREFIX + "commitment-achievement-orientation",
    "risk_orientation": _PREFIX + "challenge-risk-orientation",
    "learning_orientation": _PREFIX + "challenge-learning-orientation",
    "confidence_in_abilities": _PREFIX + "confidence-confidence-abilities",
    "interpersonal_confidence": _PREFIX + "confidence-confidence-interpersonal",
}
ALL_SCALES = list(METRIC_CODES)  # 13
DONE = (AssessmentSessionStatusChoices.COMPLETED, AssessmentSessionStatusChoices.PUBLISHED)


class MissingScores(Exception):
    """The athlete has no complete MTQPlus capture (all 13 whole-number STEN scores)."""


@functools.lru_cache(maxsize=1)
def _library_cached(path, mtime):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def library():
    path = str(settings.MTQ_CONTENT_LIBRARY)
    import os
    return _library_cached(path, os.path.getmtime(path))  # re-read when the file is edited


# ── 1. Scores ────────────────────────────────────────────────────────────────

def capture_scores(athlete):
    """The athlete's latest completed MTQPlus capture: ({scale: 1..10}, assessed_on). Raises MissingScores."""
    from assessments.models import AssessmentMetricValue

    code_to_scale = {v: k for k, v in METRIC_CODES.items()}
    rows = (
        AssessmentMetricValue.objects.filter(
            assessment_session__athlete=athlete, assessment_session__is_active=True,
            assessment_session__status__in=DONE, metric_definition__code__in=list(code_to_scale),
            numeric_value__isnull=False,
        ).select_related("metric_definition", "assessment_session").order_by("assessment_session__assessed_on", "id")
    )
    scores, dates = {}, []
    for r in rows:  # ascending, so the latest value of each scale wins
        scores[code_to_scale[r.metric_definition.code]] = r.numeric_value
        dates.append(r.assessment_session.assessed_on)
    missing = [s for s in ALL_SCALES if s not in scores]
    if missing:
        raise MissingScores("Missing MTQPlus scores: " + ", ".join(missing))
    out = {}
    for k, v in scores.items():
        if v != int(v) or not 1 <= int(v) <= 10:
            raise MissingScores(f"{k} must be a whole number 1 to 10, got {v}")
        out[k] = int(v)
    return out, max(dates)


# ── 2. Rules (repository 3.9) ────────────────────────────────────────────────

def band(lib, score):
    for key, b in lib["bands"].items():
        if b["min"] <= score <= b["max"]:
            return key, b["label"]
    return "low", lib["bands"]["low"]["label"]


REFRAME = "reframe"  # marks the low-Challenge strength card in the list returned by select()


def select(lib, scores):
    """Strengths and development areas, with the qualifiers of the rules (repository 3.9)."""
    rules = lib["rules"]
    tie = {f: i for i, f in enumerate(rules.get("tie_break_order", FACTORS))}
    desc = sorted(FACTORS, key=lambda f: (-scores[f], tie[f]))
    asc = sorted(FACTORS, key=lambda f: (scores[f], tie[f]))

    strengths = [(f, "") for f in desc if scores[f] >= rules["strength_min"]][: rules["max_strengths"]]
    if len(strengths) < rules["min_strengths"]:
        # relative strengths: the highest factors, but only from those scoring the floor (5) or more, never lower
        floor = rules.get("relative_strength_floor", 5)
        strengths = [(f, rules["relative_strength_qualifier"]) for f in desc if scores[f] >= floor][: rules["min_strengths"]]

    dev = [(f, "") for f in asc if scores[f] <= rules["development_max"]][: rules["max_development"]]
    if len(dev) < rules["max_development"] and rules.get("development_fill_from_5"):
        have = {f for f, _ in dev} | {f for f, _ in strengths}  # a strength is not also filled in as a development area
        for f in asc:
            if len(dev) >= rules["max_development"]:
                break
            if scores[f] == 5 and f not in have:
                dev.append((f, rules["pressure_qualifier"]))
    # guard: never both. A development area wins (it is the honest reading); the strengths list just gets shorter.
    dev_set = {f for f, _ in dev}
    strengths = [(f, q) for f, q in strengths if f not in dev_set]
    # still short of 3 and Challenge is low: add the "prefers structure and predictability" card (qualifier applies)
    if (len(strengths) < rules["min_strengths"] and scores.get("challenge", 10) <= rules.get("low_challenge_reframe_max", 4)
            and lib["factors"]["risk_orientation"].get("low_reframe")):
        strengths.append((REFRAME, rules["relative_strength_qualifier"]))
    return strengths, dev


def cycle_items(lib, dev_factors):
    """The neurological cycle boxes: items from the top N development factors, mixed (one from each factor first),
    at most `cycle_items_per_box` per box, no duplicates."""
    rules, F = lib["rules"], lib["factors"]
    n, per = rules.get("cycle_factors", 2), rules.get("cycle_items_per_box", 2)
    top = list(dev_factors)[:n]
    out = {k: [] for k in ("thoughts", "emotions", "body", "behaviour")}
    for k in out:
        lists = [list(F[f]["development"]["cycle"].get(k, [])) for f in top]
        for rnd in range(max((len(x) for x in lists), default=0)):  # round-robin across the factors
            for lst in lists:
                if rnd < len(lst) and lst[rnd] not in out[k] and len(out[k]) < per:
                    out[k].append(lst[rnd])
    return out


def _c_extremes(scores):
    order = GROUPS
    strongest = max(order, key=lambda c: (scores[c], -order.index(c)))
    weakest = min(reversed(order), key=lambda c: scores[c])
    if weakest == strongest:  # all equal: pick a different one so the sentence reads sensibly
        weakest = next(c for c in reversed(order) if c != strongest)
    return strongest, weakest


class _Safe(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def _fmt(text, **kw):
    return text.format_map(_Safe(kw))


# ── 3. Content (the editable draft) ──────────────────────────────────────────

def _sport_of(athlete):
    e = athlete.enrollments.filter(is_active=True).select_related("sport").order_by("-start_date").first()
    return e.sport.name if e else ""


def build_content(athlete, scores, assessed_on):
    lib = library()
    first = athlete.first_name or athlete.full_name
    people = dict(name=first, they="they", them="them", their="their")
    strengths, dev = select(lib, scores)
    strongest_c, weakest_c = _c_extremes(scores)
    cn = lib["c_names"]
    cap = cn[strongest_c][:1].upper() + cn[strongest_c][1:]
    obk, _ = band(lib, scores["overall"])
    overall_line = _fmt(lib["overall_templates"][obk], score=scores["overall"], strongest_c=cn[strongest_c],
                        weakest_c=cn[weakest_c], Strongest_c=cap, **people)
    F = lib["factors"]

    def label(f):
        return F[f]["label"]

    meaning = [overall_line]
    if strengths:
        named = [(f, q) for f, q in strengths if f != REFRAME]
        if named:
            meaning.append("Strongest areas: " + ", ".join(f"{label(f)} ({scores[f]})" for f, _ in named[:2]) + ".")
    if dev:
        meaning.append("Biggest chances to grow: " + ", ".join(f"{label(f)} ({scores[f]})" for f, _ in dev[:2]) + ".")

    def with_q(text, q):
        return f"{text.rstrip('.')} ({q})." if q else text

    cycle = cycle_items(lib, [f for f, _ in dev])

    def strength_card(f, q):
        if f == REFRAME:  # not tied to a factor, so it is never checked against a score
            r = F["risk_orientation"]["low_reframe"]
            return {"factor": None, "reframe": True, "title": r["title"], "line": with_q(r["line"], q)}
        return {"factor": f, "title": F[f]["strength"]["title"], "line": with_q(F[f]["strength"]["line"], q)}

    return {
        "library_version": lib["meta"]["version"],
        "header": {
            "name": athlete.full_name, "sport": _sport_of(athlete),
            "assessed_on": timezone.localtime(assessed_on).strftime("%d %b %Y").lstrip("0"),
        },
        "intro": _fmt(lib["fixed_text"]["intro"], **people),
        "overall_line": overall_line,
        "meaning": meaning,
        "wheel_words": {k: v for k, v in lib["wheel"]["outer_words_default"].items()},
        "strengths": [strength_card(f, q) for f, q in strengths],
        "focus": [
            {"factor": f, "title": F[f]["development"]["title"],
             "sub": f"{label(f)} · {scores[f]}/10" + (f" · {q}" if q else ""),
             "bullets": list(F[f]["development"]["focus_actions"])}
            for f, q in dev
        ],
        "inhibitors": [dict(F[f]["development"]["inhibitor"]) for f, _ in dev],
        "triggers": [dict(F[f]["development"]["trigger"]) for f, _ in dev],
        "cycle": cycle,
        "cycle_centre": lib["fixed_text"]["cycle_centre"],
        "action_framework": [
            dict(zip(("title", "line"), (s.split(":", 1)[0].strip(), s.split(":", 1)[1].strip() if ":" in s else "")))
            for s in lib["fixed_text"]["action_framework"]
        ],
        "i_statements": [{"factor": f, "label": label(f), "text": t} for f, t in lib["i_statements"].items()],
    }


# ── 4. Wheel SVG (no chart library) ──────────────────────────────────────────

_CX = _CY = 230
_R_IN, _R_SEG_IN, _R_SEG_OUT, _R_RING_IN, _R_RING_OUT = 52, 56, 186, 190, 222
_WHEEL_ORDER = [  # clockwise from 12 o'clock, 45 degrees each
    "achievement_orientation", "goal_orientation", "risk_orientation", "learning_orientation",
    "interpersonal_confidence", "confidence_in_abilities", "life_control", "emotional_control",
]
_SPLIT = {  # two short lines inside a segment
    "achievement_orientation": ("Achievement", "Orientation"), "goal_orientation": ("Goal", "Orientation"),
    "risk_orientation": ("Risk", "Orientation"), "learning_orientation": ("Learning", "Orientation"),
    "interpersonal_confidence": ("Interpersonal", "Confidence"), "confidence_in_abilities": ("Confidence", "in Abilities"),
    "life_control": ("Life", "Control"), "emotional_control": ("Emotional", "Control"),
}


def _pt(r, a):
    a = math.radians(a)
    return _CX + r * math.sin(a), _CY - r * math.cos(a)


def _n(v):
    return f"{v:.2f}"


def _esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def wheel_svg(scores, words, colours):
    """The profile wheel as clean, editable SVG (paths + text). data-slot attributes mark the dynamic parts."""
    col = {f: colours[FACTOR_GROUP[f]] for f in FACTORS}
    label = ("Mental toughness profile wheel. Overall " + str(scores["overall"]) + " out of 10. "
             + ". ".join(f"{_SPLIT[f][0]} {_SPLIT[f][1]} {scores[f]}" for f in FACTORS) + ".")
    out = ['<svg class="wheel" viewBox="0 0 460 460" xmlns="http://www.w3.org/2000/svg" role="img" '
           f'aria-label="{_esc(label)}" data-slot="wheel">',
           f'<circle cx="{_CX}" cy="{_CY}" r="{(_R_RING_IN + _R_RING_OUT) / 2}" fill="none" stroke="#e5e7eb" '
           f'stroke-width="{_R_RING_OUT - _R_RING_IN}"/>', "<defs>"]
    groups = [("control", 315, True), ("commitment", 45, True), ("challenge", 135, False), ("confidence", 225, False)]
    for g, mid, top in groups:
        r = 201 if top else 211
        a0, a1 = (mid - 40, mid + 40) if top else (mid + 40, mid - 40)
        (x0, y0), (x1, y1) = _pt(r, a0), _pt(r, a1)
        out.append(f'<path id="g-{g}" d="M{_n(x0)} {_n(y0)} A{r} {r} 0 0 {1 if top else 0} {_n(x1)} {_n(y1)}"/>')
    out.append("</defs>")
    for g, mid, top in groups:
        out.append(f'<text class="w-group" font-size="13" font-weight="800" letter-spacing="2.2" fill="{colours[g]}" text-anchor="middle">'
                   f'<textPath href="#g-{g}" startOffset="50%" data-slot="wheel-group-{g}">{g.upper()}</textPath></text>')
    for i, f in enumerate(_WHEEL_ORDER):
        a0, a1 = i * 45, i * 45 + 45
        (x0, y0), (x1, y1) = _pt(_R_SEG_OUT, a0), _pt(_R_SEG_OUT, a1)
        (x2, y2), (x3, y3) = _pt(_R_SEG_IN, a1), _pt(_R_SEG_IN, a0)
        out.append(f'<path d="M{_n(x0)} {_n(y0)} A{_R_SEG_OUT} {_R_SEG_OUT} 0 0 1 {_n(x1)} {_n(y1)} '
                   f'L{_n(x2)} {_n(y2)} A{_R_SEG_IN} {_R_SEG_IN} 0 0 0 {_n(x3)} {_n(y3)} Z" fill="{col[f]}" '
                   f'stroke="#fff" stroke-width="2.5"/>')
    for i, f in enumerate(_WHEEL_ORDER):
        mid = i * 45 + 22.5
        l1, l2 = _SPLIT[f]
        lx, ly = _pt(138, mid)
        out.append(f'<text class="w-name" x="{_n(lx)}" y="{_n(ly)}" text-anchor="middle" font-size="14.5" font-weight="700" fill="#fff">'
                   f'<tspan x="{_n(lx)}" dy="-2" data-slot="wheel-name-{f}">{l1}</tspan>'
                   f'<tspan x="{_n(lx)}" dy="16">{l2}</tspan></text>')
        sx, sy = _pt(78, mid)
        out.append(f'<circle cx="{_n(sx)}" cy="{_n(sy)}" r="17" fill="#fff"/>')
        out.append(f'<text class="w-score" x="{_n(sx)}" y="{_n(sy + 1)}" text-anchor="middle" dominant-baseline="central" font-size="21" '
                   f'font-weight="800" fill="{col[f]}" data-slot="wheel-score-{f}">{scores[f]}</text>')
    out.append(f'<circle cx="{_CX}" cy="{_CY}" r="{_R_IN}" fill="#fff" stroke="#d1d5db" stroke-width="2"/>')
    out.append(f'<text class="w-label" x="{_CX}" y="{_CY - 22}" text-anchor="middle" font-size="8.4" font-weight="800" letter-spacing=".4" fill="#4b5563">OVERALL</text>')
    out.append(f'<text class="w-label" x="{_CX}" y="{_CY - 11}" text-anchor="middle" font-size="7.6" font-weight="800" letter-spacing=".2" fill="#4b5563">MENTAL TOUGHNESS</text>')
    out.append(f'<text class="w-big" x="{_CX}" y="{_CY + 24}" text-anchor="middle" font-size="36" font-weight="800" fill="#111827">'
               f'<tspan data-slot="wheel-score-overall">{scores["overall"]}</tspan><tspan font-size="16" fill="#4b5563">/10</tspan></text>')
    for key, ang, width in (("top", 0, None), ("right", 90, None), ("bottom", 180, None), ("left", 270, None)):
        word = _esc(str(words.get(key, "")).upper())
        w = max(52, int(len(word) * 10.4 + 24))
        x, y = _pt(206, ang)
        horiz = ang in (0, 180)
        rw, rh = (w, 24) if horiz else (24, w)
        out.append(f'<rect x="{_n(x - rw / 2)}" y="{_n(y - rh / 2)}" width="{rw}" height="{rh}" rx="12" fill="#fff" stroke="#d1d5db"/>')
        tr = "" if horiz else f' transform="rotate({90 if ang == 90 else -90} {_n(x)} {_n(y)})"'
        out.append(f'<text class="w-word" x="{_n(x)}" y="{_n(y + 1)}" text-anchor="middle" dominant-baseline="central" font-size="12" '
                   f'font-weight="800" letter-spacing="1.4" fill="#111827"{tr} data-slot="wheel-word-{key}">{word}</text>')
    out.append("</svg>")
    return "\n".join(out)


def cycle_svg(centre_text):
    """Four circles in a loop with arrows. The text boxes around it are HTML so they can reflow."""
    head, _, tail = centre_text.partition(":")
    words, lines, cur = head.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > 17 and cur:
            lines.append(cur); cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur + (":" if tail else ""))
    tail = tail.strip().replace(" - ", " · ")
    centre = "".join(f'<text x="134" y="{72 + 13 * i}" font-size="10.5" font-weight="600">{_esc(l)}</text>'
                     for i, l in enumerate(lines))
    ty = 72 + 13 * len(lines) + 4
    centre += f'<text x="134" y="{ty}" font-size="10.5" font-weight="800" fill="#6366f1">{_esc(tail)}</text>'
    return f'''<svg class="cycle-svg" viewBox="0 0 268 170" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Thoughts, emotions, physical responses, behaviour">
<defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#6b7280"/></marker></defs>
<g stroke="#6b7280" stroke-width="2.2" fill="none" marker-end="url(#ah)"><path d="M66 42H196"/><path d="M236 74V96"/><path d="M200 128H70"/><path d="M32 96V74"/></g>
<g font-size="10" font-weight="800" fill="#fff" text-anchor="middle">
<circle cx="36" cy="42" r="29" fill="#C0262D"/><text x="36" y="45">Thoughts</text>
<circle class="cy-emo" cx="232" cy="42" r="29" fill="#E8821E"/><text x="232" y="45">Emotions</text>
<circle cx="232" cy="128" r="29" fill="#2F6FC0"/><text x="232" y="125">Physical</text><text x="232" y="136">Responses</text>
<circle cx="36" cy="128" r="29" fill="#0E7A4F"/><text x="36" y="131">Behaviour</text></g>
<g text-anchor="middle" fill="#111827" data-slot="cycle-centre">{centre}</g></svg>'''


# ── 5. Icons (Lucide, ISC licence: https://lucide.dev) ───────────────────────

LUCIDE = {
    "waves": '<path d="M2 6c.6.5 1.2 1 2.5 1C7 7 7 5 9.5 5c2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/><path d="M2 12c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/><path d="M2 18c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/>',
    "compass": '<circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>',
    "flag": '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" x2="4" y1="22" y2="15"/>',
    "trophy": '<path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2Z"/>',
    "zap": '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>',
    "lightbulb": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
    "shield-check": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
}
FACTOR_ICON = {
    "emotional_control": "waves", "life_control": "compass", "goal_orientation": "flag",
    "achievement_orientation": "trophy", "risk_orientation": "zap", "learning_orientation": "lightbulb",
    "confidence_in_abilities": "shield-check", "interpersonal_confidence": "users",
}


def icon_svg(factor):
    return ('<svg viewBox="0 0 24 24" aria-hidden="true">' + LUCIDE[FACTOR_ICON.get(factor, "flag")] + "</svg>")


# ── 6. Logos (embedded, so the PDF needs no network and the page needs no static path) ─────────────────

def _static_path(*parts):
    from pathlib import Path
    return Path(settings.BASE_DIR, "core", "static", *parts)


def _data_uri(path, max_width=None, trim_white=False):
    from PIL import Image, ImageChops

    img = Image.open(path).convert("RGBA")
    if trim_white:  # partner logos come with a lot of white margin
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        flat = Image.alpha_composite(bg, img)
        box = ImageChops.difference(flat.convert("RGB"), Image.new("RGB", img.size, (255, 255, 255))).getbbox()
        if box:
            img = img.crop(box)
    if max_width and img.width > max_width:
        img = img.resize((max_width, round(img.height * max_width / img.width)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


@functools.lru_cache(maxsize=1)
def assets():
    """Header logo (site header assets, highest-resolution PNG: there is no SVG) and the partner logos."""
    out = {"logo": None, "mtqplus": None, "aqr": None, "missing": []}
    logo = _static_path("landing", "branding", "logo-horizontal-light.png")  # dark text, for light backgrounds
    if logo.exists():
        out["logo"] = _data_uri(logo, max_width=1400)
    else:
        out["missing"].append(str(logo))
    for key in ("mtqplus", "aqr"):
        found = next((f for f in sorted(_static_path("branding", "partners").glob(f"{key}.*"))
                      if f.suffix.lower() in (".svg", ".png", ".jpg", ".jpeg")), None)
        if found and found.suffix.lower() == ".svg":
            out[key] = _svg_uri(found)
        elif found:
            out[key] = _data_uri(found, max_width=700, trim_white=True)
        else:
            out["missing"].append(f"backend/core/static/branding/partners/{key}.*")
    if out["missing"]:
        log.warning("MTQ summary: partner/brand logo file(s) missing, showing text names instead: %s", out["missing"])
    return out


def _svg_uri(path):
    return "data:image/svg+xml;base64," + base64.b64encode(path.read_bytes()).decode()


# ── 7. Render ────────────────────────────────────────────────────────────────

def assessor_details(summary):
    """(name, licence number) printed on the summary. The assessor is stored on the MTQ assessment: an in-house
    licensed assessor or an external one (then the organisation is shown after the name)."""
    a = summary.mtq_assessment
    if a is not None:
        name, org, licence = a.assessor_details()
        if a.assessor_user_id is None and org:
            name = f"{name}, {org}" if name else org
        return name, licence
    u = summary.assessor
    name = (u.get_full_name() or u.get_username()) if u else ""
    sp = getattr(u, "staff_profile", None) if u else None
    return name, (sp.mtq_licence_number if sp else "")


def text_load(c):
    """Rough amount of text on the page; used to pick a denser type size when a coach has written a lot."""
    def n(x):
        if isinstance(x, str):
            return len(x)
        if isinstance(x, dict):
            return sum(n(v) for k, v in x.items() if k not in ("factor", "library_version"))
        if isinstance(x, (list, tuple)):
            return sum(n(v) for v in x)
        return 0
    return n({k: v for k, v in c.items() if k not in ("wheel_words", "header", "cycle_centre")})


DENSE_AT, DENSER_AT = 3300, 3900  # calibrated on the default library wording (about 3000 characters)


def context(summary, draft=None):
    lib = library()
    c = summary.content or {}
    colours = {g: v["colour"] for g, v in lib["wheel"]["groups"].items()}
    scores = {k: int(v) for k, v in (summary.scores or {}).items()}
    a_name, licence = assessor_details(summary)
    disclaimer = _fmt(lib["fixed_text"]["partner_disclaimer"],
                      assessor_name=a_name or "assessor name not recorded", licence_number=licence or "not recorded")
    a = assets()
    return {
        "s": summary, "c": c, "scores": scores,
        "density": ("denser" if text_load(c) > DENSER_AT else "dense" if text_load(c) > DENSE_AT else ""),
        "is_draft": (not summary.is_approved) if draft is None else draft,
        "wheel": wheel_svg(scores, c.get("wheel_words", {}), colours),
        "cycle_svg": cycle_svg(c.get("cycle_centre", lib["fixed_text"]["cycle_centre"])),
        "group_colours": colours,
        "i_rows": [dict(r, colour=colours[FACTOR_GROUP.get(r["factor"], "control")]) for r in c.get("i_statements", [])],
        "strengths": [dict(x, icon=icon_svg(x["factor"])) for x in c.get("strengths", [])],
        "focus": [dict(x, icon=icon_svg(x["factor"])) for x in c.get("focus", [])],
        "assessor_name": a_name, "licence": licence, "disclaimer": disclaimer,
        "logo": a["logo"], "mtqplus_logo": a["mtqplus"], "aqr_logo": a["aqr"],
        "legend": [(g, colours[g]) for g in GROUPS],
    }


def render_html(summary, toolbar=None):
    """`toolbar` ({back_url, back_label, pdf_url}) is only given for the on-screen page; the PDF has none."""
    ctx = context(summary)
    ctx["toolbar"] = toolbar
    return render_to_string("mtq/summary.html", ctx)


def render_pdf(html):
    """A4 landscape, one page, via headless Chromium (Playwright)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="load")
            pdf = page.pdf(format="A4", landscape=True, print_background=True, prefer_css_page_size=True)
        finally:
            browser.close()
    import re
    pages = len(re.findall(rb"/Type\s*/Page(?![s\w])", pdf))
    if pages > 1:
        log.warning("MTQ summary PDF has %s pages; it must fit one page", pages)
    return pdf


# ── 8. Generate / refresh the draft ──────────────────────────────────────────

def _assessment_for(summary):
    athlete = summary.cycle.program.athlete
    return summary.mtq_assessment or athlete.mtq_assessments.filter(is_active=True).order_by("-completed_on", "-id").first()


def generate(summary):
    """Fill `scores` and `content` of a DRAFT summary from the MTQPlus assessment (the one linked, else the athlete's
    latest). Scores always come from the AQR reports."""
    if summary.is_approved:
        raise ValueError("An approved summary is not regenerated. Set it back to draft first.")
    athlete = summary.cycle.program.athlete
    a = _assessment_for(summary)
    if a is not None:
        from datetime import datetime as _dt

        scores = {k: int(v) for k, v in a.scores.items()}
        assessed_on = timezone.make_aware(_dt.combine(a.completed_on, _dt.min.time().replace(hour=12)))
        summary.mtq_assessment = a
    else:
        scores, assessed_on = capture_scores(athlete)
    summary.scores = scores
    summary.content = build_content(athlete, scores, assessed_on)
    summary.source = "generated"
    summary.save()
    return summary
