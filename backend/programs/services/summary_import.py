"""Import an existing assessor / SME summary into the summary draft (decision D-026).

Accepted: .docx, a text PDF, or an image (png / jpg, kept as a reference only: no OCR, no AI).
Scores ALWAYS come from the AQR reports: nothing in an imported file can change them. Sections are found by their
headings (see `import.sections` in the content library); text that is not shown on the summary, or that matches no
section, goes to the summary's coach notes: nothing is dropped silently. `consistency_warnings` checks any draft
(imported or edited) against the scores.

Tuned on the SME's real summaries: headings and item titles are both bold, so a bold line is only a *section heading*
when it names a section (outside any brackets: "Emotional Regulation (Baseline Strength)" is a title, "Competitive
Strengths" is a heading), is ALL CAPS, starts with an emoji and has no number, or is clearly larger than the body text.
"""
from __future__ import annotations

import hashlib
import io
import re

from django.core.files.base import ContentFile

from . import mtq_summary as ms

DOCX_MAGIC = b"PK"
IMAGE_EXT = (".png", ".jpg", ".jpeg")
H, T, B = "h", "t", "b"  # a line is a section heading, an item title (bold), or body text


class ImportError_(ValueError):
    def __init__(self, messages):
        self.messages = [messages] if isinstance(messages, str) else list(messages)
        super().__init__(" ".join(self.messages))


# ── 0. Text clean-up ─────────────────────────────────────────────────────────

_CITATION = re.compile(r"\s*\[[^\]]*\|\s*(?:PDF|DOCX?)\s*\]\s*,?")
_LEAD = re.compile(r"^[^\w“\"'(]+", re.UNICODE)       # emoji, bullets, arrows, dashes before the first letter
_NUM = re.compile(r"^\W*\d+[.)\s]+")                    # "1.", "2)", "✅ 1."


_FOUR_BYTE = re.compile("[𐀀-􏿿]")  # emoji: the database column may not store them (utf8mb3)


def clean(text):
    t = _FOUR_BYTE.sub("", _CITATION.sub("", text or "")).replace(chr(0x200B), "")
    return re.sub(r"[ 	]+", " ", t).strip()


def strip_lead(text):
    return _LEAD.sub("", clean(text)).strip()


def starts_with_symbol(text):
    t = clean(text)
    return bool(t) and not (t[0].isalnum() or t[0] in "“\"'(")


def is_numbered(text):
    t = clean(text)
    return bool(_NUM.match(t)) or bool(re.match(r"^\W*\d\W", t))


def _is_short(t):
    return 0 < len(t) <= 90 and not t.rstrip().endswith((".", ",", ";")) and len(t.split()) <= 12


# ── 1. Read the file into [(text, kind)] ─────────────────────────────────────

def section_of(heading, lib):
    h = strip_lead(heading).lower().replace("’", "'")
    h = re.sub(r"\([^)]*\)", " ", h)  # words inside brackets never name a section
    for key, phrases in lib["import"]["sections"].items():
        for p in phrases:
            p = p.lower().replace("’", "'")
            if p.startswith("="):
                if re.sub(r"[^a-z' ]", "", h).strip() == p[1:]:
                    return key
            elif re.search(r"(?<![a-z])" + re.escape(p) + r"(?![a-z])", h):
                return key
    return None


def _kind(text, bold, big, style_heading, lib):
    """h = section heading, t = bold item title, b = body."""
    t = clean(text)
    subs = tuple(s.lower() for s in lib["import"].get("sub_labels", []))
    if strip_lead(t).lower().startswith(subs):  # "On the field:", "Performance impact:" are labels inside an item
        return B
    if style_heading:
        return H
    if not _is_short(t):
        return B
    if big:
        return H
    if bold or (t.isupper() and len(t) > 3):
        if is_numbered(t):
            return T
        if section_of(t, lib) is not None or (t.isupper() and len(t) > 3) or starts_with_symbol(t):
            return H
        return T
    return B


def read_docx(data, lib):
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(data))
    lines = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, doc)
            t = clean(p.text)
            if not t:
                continue
            style = (p.style.name or "").lower() if p.style is not None else ""
            runs = [r for r in p.runs if r.text.strip()]
            bold = bool(runs) and all(r.bold or (r.style is not None and r.style.font.bold) for r in runs)
            kind = _kind(t, bold, False, style.startswith(("heading", "title")), lib)
            if kind == B and style.startswith("list"):
                t = "• " + t
            lines.append((t, kind))
        elif tag == "tbl":
            for row in Table(child, doc).rows:
                cells = []
                for c in row.cells:
                    c = clean(c.text)
                    if c and c not in cells:
                        cells.append(c)
                if len(cells) == 2 and len(cells[0].split()) <= 8:
                    lines.append((f"{cells[0]}: {cells[1]}", B))
                elif cells:
                    lines.append((" ".join(cells), B))
    return lines


def read_pdf(data, lib):
    import pdfplumber
    from statistics import median

    raw = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            for ln in page.extract_text_lines(return_chars=True) or []:
                t = clean(ln["text"])
                if not t:
                    continue
                chars = [c for c in ln["chars"] if c["text"].strip()]
                size = sum(c["size"] for c in chars) / max(len(chars), 1)
                bold = sum("bold" in c["fontname"].lower() for c in chars) / max(len(chars), 1)
                raw.append((t, size, bold))
    if not raw or sum(len(t) for t, _, _ in raw) < 40:
        raise ImportError_("This PDF has no readable text (it may be a scan). Upload it as an image instead, or as a Word file.")
    base = median(s for _, s, _ in raw)
    out = []  # (text, kind), wrapped lines joined into paragraphs
    for t, size, bold in raw:
        kind = _kind(t, bold > .6, size > base * 1.12, False, lib)
        is_bullet = bool(re.match(r"^\s*(?:[•·▪●○◦\-–—*]|o)\s", t))
        if out and kind == B and out[-1][1] == B and not is_bullet and not re.search(r"[.!?:;]$", out[-1][0]):
            out[-1] = (out[-1][0] + " " + t, B)  # a wrapped line continues the previous paragraph
        else:
            out.append((t, kind))
    return out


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


# ── 2. Sections and items ────────────────────────────────────────────────────

def split_sections(lines, lib):
    """[(section_key | None, heading, [(text, kind)])]. Text before the first heading has heading ''."""
    blocks, cur = [], ["", None, []]
    for text, kind in lines:
        if kind == H:
            if cur[2] or cur[1] is not None:
                blocks.append(cur)
            cur = [text, section_of(text, lib), []]
        else:
            cur[2].append((text, kind))
    if cur[2] or cur[1] is not None:
        blocks.append(cur)
    return [(sec, strip_lead(head), paras) for head, sec, paras in blocks]


_BULLET = re.compile(r"^\s*(?:[•·▪●○◦\-–—*]|\d{1,2}[.)]|o(?=\s))\s*")


def items_of(paras, lib):
    """[(text, kind)] -> items {title, body[], extra[]}.
    With bold titles, each title starts an item; plain lines are its body; 'On the field:' / 'Performance impact:' /
    'Athlete lens:' lines are its extras. Without bold titles: 'Title: text' splits, otherwise each line is an item."""
    subs = tuple(s.lower() for s in lib["import"].get("sub_labels", []))

    def is_sub(t):
        return strip_lead(t).lower().startswith(subs)

    items = []
    if any(k == T for _, k in paras):
        for text, kind in paras:
            if kind == T:
                items.append({"title": strip_lead(_NUM.sub("", clean(text))), "body": [], "extra": []})
                continue
            t = _BULLET.sub("", clean(text)).strip()
            if not t:
                continue
            if not items:
                items.append({"title": "", "body": [t], "extra": []})
            elif is_sub(t):
                items[-1]["extra"].append(strip_lead(t))
            else:
                items[-1]["body"].append(t)
        return items
    for text, _ in paras:
        t = _BULLET.sub("", clean(text)).strip()
        if not t:
            continue
        if items and is_sub(t):
            items[-1]["extra"].append(strip_lead(t))
            continue
        m = re.match(r"^(.{2,70}?)\s*(?::|\s[–—-]\s)\s*(.+)$", t)
        if m and len(m.group(1).split()) <= 8:
            items.append({"title": m.group(1).strip(), "body": [m.group(2).strip()], "extra": []})
        else:
            items.append({"title": "", "body": [t], "extra": []})
    return items


def map_factor(item, lib):
    """The factor an item is about: keyword hits, the title counting three times. None if nothing matches."""
    title = item["title"].lower()
    body = " ".join(item["body"] + item["extra"]).lower()
    best, best_score = None, 0
    for f in ms.FACTORS:
        score = 0
        label = lib["factors"][f]["label"].lower()  # naming the factor itself is the strongest signal
        for kw in lib["import"]["factor_keywords"].get(f, []) + [label]:
            kw = kw.lower()  # a longer keyword is more specific ("interpersonal" beats a bare "confidence")
            score += (3 * title.count(kw) + body.count(kw)) * len(kw)
        if score > best_score:
            best, best_score = f, score
    return best


def _as_title(text):
    t = clean(text).rstrip(".")
    return t if len(t) <= 70 else t[:67].rsplit(" ", 1)[0] + "…"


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
    report = {"file": name, "kind": None, "found": [], "unmapped": [], "coach_notes_added": False, "notes": []}

    def keep_reference():
        summary.reference_file.save(name, ContentFile(data), save=False)
        summary.reference_name = name

    def note(heading, text):
        _note(summary, heading, text)
        report["coach_notes_added"] = True
        report["notes"].append(heading)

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

    found = {}  # the first block of each section is used; later blocks of the same kind go to the coach notes
    for sec, head, paras in sections:
        text = "\n".join(clean(t) for t, _ in paras)
        if sec is None:
            if text.strip():
                note(head or "text before the first heading", text)
        elif sec in found:
            if text.strip():
                note(f"a second '{head}' section (the first one was used)", text)
        else:
            found[sec] = (head, paras)

    if "overall" in found:
        text = " ".join(clean(t) for t, _ in found["overall"][1])
        keep, rest = shorten(text, lib["import"].get("max_overall_sentences", 3))
        if keep:
            c["overall_line"] = keep
            c["meaning"] = [keep] + list(c.get("meaning", [])[1:])
            report["found"].append("overall")
        if rest:
            note("profile / overview (rest of the text)", rest)

    # strengths: title + first line on the card; everything else goes to the coach notes
    if "strengths" in found:
        cards = []
        for i in items_of(found["strengths"][1], lib):
            f = map_factor(i, lib)
            if not i["title"] and i["body"]:  # bullet-only list: the bullet is the title
                i = dict(i, title=_as_title(i["body"][0]), body=[])
            title = i["title"] or (F[f]["strength"]["title"] if f else "Strength")
            line = i["body"][0] if i["body"] else ""
            rest = i["body"][1:] + i["extra"]
            if len(cards) < 5:
                cards.append({"factor": f, "title": title, "line": line})
                if rest:
                    note(f"strength '{title}' (details not on the summary)", "\n".join(rest))
            else:
                note(f"strengths beyond the fifth: '{title}'", "\n".join(i["body"] + i["extra"]))
        if cards:
            c["strengths"] = cards
            report["found"].append("strengths")

    # training focus actions, attached to the development area about the same factor
    actions = items_of(found["focus_actions"][1], lib) if "focus_actions" in found else []
    action_by_factor, loose = {}, []
    for a in actions:
        f = map_factor(a, lib)
        bullets = [_BULLET.sub("", b).strip() for b in a["body"]] or [a["title"]]
        (action_by_factor.setdefault(f, []) if f else loose).extend(b for b in bullets if b)

    if "development" in found:
        focus = []
        for i in items_of(found["development"][1], lib):
            f = map_factor(i, lib)
            if not i["title"] and i["body"]:
                i = dict(i, title=_as_title(i["body"][0]), body=[])
            title = i["title"] or (F[f]["development"]["title"] if f else "Development area")
            if len(focus) < 3:
                bullets = list(action_by_factor.pop(f, [])) if f else []
                if not bullets and f:
                    bullets = list(F[f]["development"]["focus_actions"])  # the library supplies actions when none were imported
                focus.append({"factor": f, "title": title,
                              "sub": (f"{F[f]['label']} · {scores[f]}/10" if f else "Imported"), "bullets": bullets[:4]})
                rest = i["body"] + i["extra"]
                if rest:
                    note(f"development area '{title}' (pattern and impact, not on the summary)", "\n".join(rest))
            else:
                note(f"development areas beyond the third: '{title}'", "\n".join(i["body"] + i["extra"]))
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
    if actions:
        report["found"].append("focus_actions")
    leftover = loose + [t for ts in action_by_factor.values() for t in ts]
    if leftover:
        note("training focus actions that matched no development area on the summary", "\n".join(f"- {t}" for t in leftover))
        report["unmapped"] += leftover

    if "coach_note" in found:
        note("coach's insight", "\n".join(clean(t) for t, _ in found["coach_note"][1]))
        report["found"].append("coach_note")

    if not (set(report["found"]) - {"coach_note"}):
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
