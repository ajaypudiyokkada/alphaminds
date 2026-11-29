"""The summary workflow shared by the staff portal editor and the (fallback) admin page: approval rules, approve, back to
draft, and applying the editor's fields to the stored content."""
from __future__ import annotations

from django.utils import timezone

from . import mtq_summary as ms, summary_import as si


def link_to_cycle(summary):
    """Link a summary to its athlete's current Elite cycle if there is one that has no summary yet. Returns the cycle or None.
    A draft never needs this; approval does."""
    from ..models import ProgramCycle, Program

    if summary.cycle_id:
        return summary.cycle
    athlete = summary.athlete
    if athlete is None:
        return None
    program = (Program.objects.filter(athlete=athlete, is_active=True, status__in=("draft", "active"),
                                      template__tier="elite").order_by("-start_date", "-id").first())
    cycle = program.current_cycle if program else None
    if cycle is None or cycle.stage == "completed" or ProgramCycle.objects.filter(pk=cycle.pk, summary__isnull=False).exists():
        return None
    summary.cycle = cycle
    summary.save(update_fields=["cycle", "updated_at"])
    return cycle


def ensure_summary(assessment):
    """The summary of an MTQ assessment: reuse it or create the draft (generated from the scores). Needs no programme."""
    from ..models import AthleteSummary

    summary = AthleteSummary.objects.filter(mtq_assessment=assessment, is_active=True).order_by("-id").first()
    created = summary is None
    if created:
        summary = AthleteSummary.objects.create(mtq_assessment=assessment)
    link_to_cycle(summary)
    if created or not summary.content:
        ms.generate(summary)
    return summary, created


def programme_state(summary):
    """(needs_programme, cycle). needs_programme is True when there is no Elite cycle to approve against."""
    cycle = link_to_cycle(summary)
    return cycle is None, cycle


def approval_problems(summary):
    """Why this summary cannot be approved yet (empty list = it can)."""
    problems = []
    if not summary.content:
        problems.append("generate or import the summary first")
        return problems
    needs_programme, cycle = programme_state(summary)
    if needs_programme:
        problems.append("start the Elite programme for this athlete first (the summary is approved as part of its Interpretation step)")
    elif cycle.stage == "assessing":
        problems.append("the baseline is not complete yet: finish the other baseline assessments, the cycle then moves to "
                        "Interpretation and the summary can be approved")
    name, licence = ms.assessor_details(summary)
    if not name:
        problems.append("set the MTQ assessment (its assessor is printed on the summary)")
    elif not licence:
        problems.append(f"{name} has no licence number recorded")
    pending = si.warnings_pending(summary)
    if pending:
        problems.append(f"{len(pending)} consistency warning(s) must be acknowledged first")
    return problems


def approve(summary, user):
    problems = approval_problems(summary)
    if problems:
        raise ValueError("; ".join(problems))
    summary.status, summary.approved_by, summary.approved_at = "approved", user, timezone.now()
    summary.save()


def unapprove(summary):
    summary.status, summary.approved_by, summary.approved_at = "draft", None, None
    summary.save()


# ── Editor fields <-> content ────────────────────────────────────────────────

N_STRENGTHS, N_FOCUS, N_ITEMS = 5, 3, 3
CYCLE_KEYS = ("thoughts", "emotions", "body", "behaviour")


def _lines(text):
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip()]


def initial_from(summary):
    """The editor's field values from the stored content."""
    c = summary.content or {}
    meaning = c.get("meaning", [])
    out = {
        "overall_line": c.get("overall_line", ""),
        "meaning_2": meaning[1] if len(meaning) > 1 else "",
        "meaning_3": meaning[2] if len(meaning) > 2 else "",
        "coach_notes": summary.coach_notes,
    }
    for k in ("top", "right", "bottom", "left"):
        out[f"word_{k}"] = c.get("wheel_words", {}).get(k, "")
    for i in range(1, N_STRENGTHS + 1):
        s = (c.get("strengths") or [])[i - 1] if len(c.get("strengths") or []) >= i else {}
        out.update({f"s{i}_factor": s.get("factor") or "", f"s{i}_title": s.get("title", ""), f"s{i}_line": s.get("line", "")})
    for i in range(1, N_FOCUS + 1):
        d = (c.get("focus") or [])[i - 1] if len(c.get("focus") or []) >= i else {}
        out.update({f"d{i}_factor": d.get("factor") or "", f"d{i}_title": d.get("title", ""),
                    f"d{i}_bullets": "\n".join(d.get("bullets", []))})
    for i in range(1, N_ITEMS + 1):
        h = (c.get("inhibitors") or [])[i - 1] if len(c.get("inhibitors") or []) >= i else {}
        t = (c.get("triggers") or [])[i - 1] if len(c.get("triggers") or []) >= i else {}
        out.update({f"h{i}_title": h.get("title", ""), f"h{i}_line": h.get("line", ""),
                    f"t{i}_title": t.get("title", ""), f"t{i}_line": t.get("line", "")})
    for k in CYCLE_KEYS:
        out[f"c_{k}"] = "\n".join((c.get("cycle") or {}).get(k, []))
    return out


def apply_fields(summary, data):
    """Write the editor's cleaned fields back into summary.content (the scores are never touched). Returns the summary."""
    lib = ms.library()
    F = lib["factors"]
    c = dict(summary.content or {})
    old_sub = {x.get("title"): x.get("sub") for x in c.get("focus", [])}
    c["overall_line"] = data["overall_line"].strip()
    meaning = [c["overall_line"]] + [m.strip() for m in (data["meaning_2"], data["meaning_3"]) if m.strip()]
    c["meaning"] = meaning
    words = dict(c.get("wheel_words", {}))
    for k in ("top", "right", "bottom", "left"):
        words[k] = (data[f"word_{k}"] or "").strip() or lib["wheel"]["outer_words_default"][k]
    c["wheel_words"] = words
    strengths = []
    for i in range(1, N_STRENGTHS + 1):
        title, line, f = data[f"s{i}_title"].strip(), data[f"s{i}_line"].strip(), data[f"s{i}_factor"] or None
        if title or line:
            strengths.append({"factor": f, "title": title, "line": line})
    c["strengths"] = strengths
    focus = []
    for i in range(1, N_FOCUS + 1):
        title, f = data[f"d{i}_title"].strip(), data[f"d{i}_factor"] or None
        bullets = _lines(data[f"d{i}_bullets"])[:4]
        if title or bullets:
            sub = old_sub.get(title) or (f"{F[f]['label']} · {summary.scores.get(f)}/10" if f else "Imported")
            if f and not (old_sub.get(title) or "").startswith(F[f]["label"]):
                sub = f"{F[f]['label']} · {summary.scores.get(f)}/10"
            focus.append({"factor": f, "title": title, "sub": sub, "bullets": bullets})
    c["focus"] = focus
    c["inhibitors"] = [{"title": data[f"h{i}_title"].strip(), "line": data[f"h{i}_line"].strip()}
                       for i in range(1, N_ITEMS + 1) if data[f"h{i}_title"].strip() or data[f"h{i}_line"].strip()]
    c["triggers"] = [{"title": data[f"t{i}_title"].strip(), "line": data[f"t{i}_line"].strip()}
                     for i in range(1, N_ITEMS + 1) if data[f"t{i}_title"].strip() or data[f"t{i}_line"].strip()]
    c["cycle"] = {k: _lines(data[f"c_{k}"])[:3] for k in CYCLE_KEYS}
    summary.content = c
    summary.coach_notes = data["coach_notes"].strip()
    summary.save()
    return summary
