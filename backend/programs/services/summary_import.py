"""Import an existing assessor / SME summary into the summary draft (decision D-026).

Accepted: .docx, a text PDF, or an image (png / jpg, kept as a reference only: no OCR, no AI).
Scores ALWAYS come from the AQR reports: nothing in an imported file can change them. Sections are found by their
headings (see `import.sections` in the content library); text that matches no section goes to the summary's coach
notes, nothing is dropped silently. `consistency_warnings` checks any draft (imported or edited) against the scores.
"""
from __future__ import annotations

import hashlib
import io
import re

from django.core.files.base import ContentFile

from . import mtq_summary as ms

DOCX_MAGIC = b"PK"
IMAGE_EXT = (".png", ".jpg", ".jpeg")


class ImportError_(ValueError):
    def __init__(self, messages):
        self.messages = [messages] if isinstance(messages, str) else list(messages)
        super().__init__(" ".join(self.messages))


# ── 1. Read the file into (heading, [paragraphs]) blocks ─────────────────────

def _is_heading_text(t):
    return 0 < len(t) <= 80 and not t.rstrip().endswith((".", ",", ";")) and len(t.split()) <= 10


def read_docx(data, lib):
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(data))
    lines = []  # (text, is_heading)
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, doc)
            t = p.text.strip()
            if not t:
                continue
            style = (p.style.name or "").lower() if p.style is not None else ""
            runs = [r for r in p.runs if r.text.strip()]
            bold = bool(runs) and all(r.bold or (r.style is not None and r.style.font.bold) for r in runs)
            # Bold short lines are item titles ("Open to Challenge") unless they are a known section heading, so only
            # a Heading style or a recognised section phrase makes a heading.
            known = _is_heading_text(t) and (bold or t.isupper()) and section_of(t, lib) is not None
            heading = style.startswith(("heading", "title")) or known
            if style.startswith("list") and not heading:
                t = "• " + t
            lines.append((t, heading))
        elif tag == "tbl":
            for row in Table(child, doc).rows:
                cells = []
                for c in row.cells:
                    c = c.text.strip()
                    if c and c not in cells:
                        cells.append(c)
                if len(cells) == 2 and len(cells[0].split()) <= 8:
                    lines.append((f"{cells[0]}: {cells[1]}", False))
                elif cells:
                    lines.append((" ".join(cells), False))
    return lines


def read_pdf(data, lib):
    import pdfplumber
    from statistics import median

    out, sizes = [], []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            for ln in page.extract_text_lines(return_chars=True) or []:
                t = (ln["text"] or "").strip()
                if not t:
                    continue
                chars = [c for c in ln["chars"] if c["text"].strip()]
                size = sum(c["size"] for c in chars) / max(len(chars), 1)
                bold = sum("bold" in c["fontname"].lower() for c in chars) / max(len(chars), 1)
                out.append((t, size, bold))
                sizes.append(size)
    if not out or sum(len(t) for t, _, _ in out) < 40:
        raise ImportError_("This PDF has no readable text (it may be a scan). Upload it as an image instead, or as a Word file.")
    base = median(sizes)
    def heading(t, size, bold):
        if not _is_heading_text(t):
            return False
        if size > base * 1.15 and (bold > .6 or t.isupper()):
            return True
        return (bold > .6 or t.isupper()) and section_of(t, lib) is not None

    return [(t, heading(t, size, bold)) for t, size, bold in out]


def read_lines(upload_name, data, lib):
    name = upload_name.lower()
    if name.endswith(".docx") and data[:2] == DOCX_MAGIC:
        try:
            return read_docx(data, lib)
        except Exception:
            raise ImportError_("The Word file could not be read. Save it again as .docx and retry.")
    if name.endswith(".pdf") and data.startswith(b"%PDF-"):
        return read_pdf(data, lib)
    raise ImportError_("Upload a .docx, a text PDF, or an image (.png or .jpg).")


# ── 2. Sections ──────────────────────────────────────────────────────────────

def section_of(heading, lib):
    h = heading.lower().replace("’", "'")
    for key, phrases in lib["import"]["sections"].items():
        if any(re.search(r"(?<![a-z])" + re.escape(p.lower().replace("’", "'")) + r"(?![a-z])", h) for p in phrases):
            return key
    return None


def split_sections(lines, lib):
    """[(section_key | None, heading, [paragraphs])]. Text before the first heading has heading ''."""
    blocks, cur = [], ("", None, [])
    for text, is_heading in lines:
        if is_heading:
            if cur[2] or cur[1] is not None:
                blocks.append(cur)
            cur = (text, section_of(text, lib), [])
        else:
            cur[2].append(text)
    if cur[2] or cur[1] is not None:
        blocks.append(cur)
    return [(sec, head, paras) for head, sec, paras in blocks]


_BULLET = re.compile(r"^\s*(?:[•·▪●○◦\-–—*]|\d{1,2}[.)])\s*")


def items_of(paras, lib):
    """Paragraphs -> items {title, line, bullets}. 'Title: text' and 'Title - text' split; a short line with no full stop
    followed by prose is a title; lines starting with a sub-label ('On the field: ...') continue the previous item."""
    subs = tuple(s.lower() for s in lib["import"].get("sub_labels", []))
    items, i = [], 0
    paras = [p.strip() for p in paras if p.strip()]
    while i < len(paras):
        raw = paras[i]
        bullet = bool(_BULLET.match(raw))
        t = _BULLET.sub("", raw).strip()
        low = t.lower()
        if items and low.startswith(subs):
            items[-1]["line"] = (items[-1]["line"] + " " + t).strip()
            i += 1
            continue
        m = re.match(r"^(.{2,70}?)\s*(?::|\s[–—-]\s)\s*(.+)$", t)
        if m and len(m.group(1).split()) <= 8:
            items.append({"title": m.group(1).strip(), "line": m.group(2).strip(), "bullets": [], "bullet": bullet})
        elif len(t.split()) <= 7 and not t.endswith((".", "!", "?")) and not bullet and i + 1 < len(paras):
            items.append({"title": t, "line": "", "bullets": [], "bullet": False})
        elif items and not items[-1]["line"] and not items[-1]["bullets"] and not items[-1]["bullet"] and not bullet:
            items[-1]["line"] = t
        elif items and bullet and not items[-1]["bullet"]:
            items[-1]["bullets"].append(t)
        else:
            items.append({"title": "", "line": t, "bullets": [], "bullet": bullet})
        i += 1
    return items


def map_factor(item, lib):
    """The factor an item is about: keyword hits, the title counting three times. None if nothing matches."""
    title, body = item["title"].lower(), (item["line"] + " " + " ".join(item["bullets"])).lower()
    best, best_score = None, 0
    for f in ms.FACTORS:
        score = 0
        for kw in lib["import"]["factor_keywords"].get(f, []):
            kw = kw.lower()
            score += 3 * title.count(kw) + body.count(kw)
        if score > best_score:
            best, best_score = f, score
    return best


def shorten(text, n):
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(sentences[:n]), " ".join(sentences[n:])


# ── 3. Apply to the summary draft ────────────────────────────────────────────

def _note(summary, heading, text):
    block = f"From the imported summary, {heading}:\n{text}".strip()
    summary.coach_notes = (summary.coach_notes + "\n\n" if summary.coach_notes else "") + block


def import_summary(summary, upload):
    """Import `upload` into the DRAFT `summary`. Returns a report dict. Raises ImportError_."""
    if summary.is_approved:
        raise ImportError_("An approved summary cannot be changed. Set it back to draft first.")
    name = getattr(upload, "name", "file")
    data = upload.read()
    if len(data) > 15 * 1024 * 1024:
        raise ImportError_("The file is larger than 15 MB.")
    low = name.lower()
    report = {"file": name, "kind": None, "found": [], "unmapped": [], "coach_notes_added": False}

    def keep_reference():
        summary.reference_file.save(name, ContentFile(data), save=False)
        summary.reference_name = name

    if low.endswith(IMAGE_EXT):
        keep_reference()
        summary.save()
        report["kind"] = "image"
        return report

    lib = ms.library()
    lines = read_lines(name, data, lib)
    sections = split_sections(lines, lib)
    if not any(sec for sec, _, _ in sections):
        raise ImportError_("No known section headings were found (Strengths, Development Opportunities, Key Mental Training "
                           "Focus Areas, Profile / Summary, Coach's Insight). Nothing was imported.")
    if not summary.scores or not summary.content:
        ms.generate(summary)  # the base draft and the scores come from the AQR reports, never from the imported file
    scores, c = summary.scores, summary.content
    F = lib["factors"]
    found = {}
    for sec, head, paras in sections:
        if sec is None:
            if paras:
                _note(summary, head or "text before the first heading", "\n".join(paras))
                report["coach_notes_added"] = True
            continue
        found.setdefault(sec, []).append((head, paras))

    # overall line
    if "overall" in found:
        text = " ".join(" ".join(p) for _, p in found["overall"])
        keep, rest = shorten(text, lib["import"].get("max_overall_sentences", 3))
        c["overall_line"] = keep
        c["meaning"] = [keep] + [m for m in c.get("meaning", [])[1:]]
        if rest:
            _note(summary, "profile / overview (rest of the text)", rest)
            report["coach_notes_added"] = True
        report["found"].append("overall")

    # strengths
    if "strengths" in found:
        items = [i for _, p in found["strengths"] for i in items_of(p, lib)]
        cards = []
        for i in items[:5]:
            f = map_factor(i, lib)
            cards.append({"factor": f, "title": i["title"] or (F[f]["strength"]["title"] if f else "Strength"),
                          "line": i["line"] or " ".join(i["bullets"])})
        for i in items[5:]:
            _note(summary, "strengths (more than 5)", f"{i['title']}: {i['line']}".strip(": "))
            report["coach_notes_added"] = True
        if cards:
            c["strengths"] = cards
            report["found"].append("strengths")

    # focus actions, then development areas
    actions = [i for _, p in found.get("focus_actions", []) for i in items_of(p, lib)]
    action_by_factor, loose = {}, []
    for a in actions:
        f = map_factor(a, lib)
        text = (a["title"] + (": " if a["title"] and a["line"] else "") + a["line"]).strip() or " ".join(a["bullets"])
        (action_by_factor.setdefault(f, []) if f else loose).append(text)
    if "development" in found:
        items = [i for _, p in found["development"] for i in items_of(p, lib)]
        focus = []
        for i in items[:3]:
            f = map_factor(i, lib)
            bullets = list(i["bullets"]) + action_by_factor.pop(f, []) if f else list(i["bullets"])
            if not bullets and i["line"]:
                bullets = [i["line"]]
            if not bullets and f:
                bullets = list(F[f]["development"]["focus_actions"])
            focus.append({"factor": f, "title": i["title"] or (F[f]["development"]["title"] if f else "Development area"),
                          "sub": (f"{F[f]['label']} · {scores[f]}/10" if f else "Imported"), "bullets": bullets})
        for i in items[3:]:
            _note(summary, "development areas (more than 3)", f"{i['title']}: {i['line']}".strip(": "))
            report["coach_notes_added"] = True
        if focus:
            c["focus"] = focus
            report["found"].append("development")
            mapped = [x["factor"] for x in focus if x["factor"]]
            if mapped:  # inhibitors, triggers and the cycle are not in an imported summary: the library supplies them
                c["inhibitors"] = [dict(F[f]["development"]["inhibitor"]) for f in mapped]
                c["triggers"] = [dict(F[f]["development"]["trigger"]) for f in mapped]
                cyc = {k: [] for k in ("thoughts", "emotions", "body", "behaviour")}
                for f in mapped:
                    for k in cyc:
                        for item in F[f]["development"]["cycle"].get(k, []):
                            if item not in cyc[k] and len(cyc[k]) < 2:
                                cyc[k].append(item)
                c["cycle"] = cyc
    # actions that did not attach to a factor card
    leftover = loose + [t for ts in action_by_factor.values() for t in ts]
    if actions:
        report["found"].append("focus_actions")
    if leftover:
        _note(summary, "training focus actions that matched no development area", "\n".join(f"- {t}" for t in leftover))
        report["unmapped"] += leftover
        report["coach_notes_added"] = True

    # coach's insight
    if "coach_note" in found:
        _note(summary, "coach's insight", "\n".join("\n".join(p) for _, p in found["coach_note"]))
        report["found"].append("coach_note")
        report["coach_notes_added"] = True

    got_main = {"overall", "strengths", "development"} & set(report["found"])
    if not got_main and "focus_actions" not in report["found"] and "coach_note" not in report["found"]:
        raise ImportError_("The headings were recognised but no content could be read under them. Nothing was imported.")
    all_main = {"overall", "strengths", "development"} <= set(report["found"])
    summary.source = "imported" if all_main else "mixed"
    summary.content = c
    keep_reference()
    summary.warnings_ack_hash = ""
    summary.save()
    report["kind"] = "document"
    report["source"] = summary.source
    report["items"] = {"strengths": len(c.get("strengths", [])), "focus": len(c.get("focus", []))}
    return report


# ── 4. Consistency check (imported or edited drafts) ─────────────────────────

def consistency_warnings(summary):
    """Plain-language warnings: a strength on a factor scoring 4 or less, a development area on a factor scoring 6 or more,
    a factor in both lists. Needs the scores; returns [] if there is no content yet."""
    c, scores = summary.content or {}, summary.scores or {}
    if not c or not scores:
        return []
    F = ms.library()["factors"]
    label = lambda f: F[f]["label"]
    lib_rules = ms.library()["rules"]
    strong = [(x.get("factor"), x.get("title", "")) for x in c.get("strengths", []) if x.get("factor")]
    dev = [(x.get("factor"), x.get("title", "")) for x in c.get("focus", []) if x.get("factor")]
    out = []
    for f, title in strong:
        if scores.get(f, 5) <= lib_rules["development_max"]:
            out.append(f"Strength '{title}' is about {label(f)}, which scored {scores[f]} (4 or below).")
    for f, title in dev:
        if scores.get(f, 5) >= lib_rules["strength_min"]:
            out.append(f"Development area '{title}' is about {label(f)}, which scored {scores[f]} (6 or above).")
    both = {f for f, _ in strong} & {f for f, _ in dev}
    for f in sorted(both, key=ms.FACTORS.index):
        out.append(f"{label(f)} appears as both a strength and a development area.")
    return out


def unlinked_items(summary):
    """Titles of strengths / development areas that are not tied to a factor (so they cannot be checked). Informational."""
    c = summary.content or {}
    return [x.get("title") or "(untitled)" for x in c.get("strengths", []) + c.get("focus", []) if not x.get("factor")]


def warnings_hash(warnings):
    return hashlib.sha256("\n".join(warnings).encode()).hexdigest() if warnings else ""


def warnings_pending(summary):
    """Warnings that still need an acknowledgement before approval (empty list = may approve)."""
    w = consistency_warnings(summary)
    if w and summary.warnings_ack_hash == warnings_hash(w):
        return []
    return w
